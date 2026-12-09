// rick.rs — рикролл в символах, нативный плеер (только std, без крейтов).
//
//   rick.exe                      авто: клип из cache\ рядом с exe, иначе rick.dat
//   rick.exe play <video> [...]   видео -> ffmpeg -> символы -> консоль
//   rick.exe anim <file.dat>      проиграть готовую ANSI-анимацию
//
// опции: --fps N  --mode ascii|blocks  --width N  --no-audio  --loops N  --duration S

use std::collections::HashMap;
use std::env;
use std::fs;
use std::io::{self, Read, Write};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

static STOP: AtomicBool = AtomicBool::new(false);

type HANDLE = isize;

#[repr(C)]
struct Coord {
    x: i16,
    y: i16,
}

#[repr(C)]
struct SmallRect {
    left: i16,
    top: i16,
    right: i16,
    bottom: i16,
}

#[repr(C)]
struct ConsoleInfo {
    size: Coord,
    cursor: Coord,
    attrs: u16,
    window: SmallRect,
    max_window: Coord,
}

extern "system" {
    fn GetStdHandle(n: u32) -> HANDLE;
    fn GetConsoleScreenBufferInfo(h: HANDLE, p: *mut ConsoleInfo) -> i32;
    fn GetConsoleMode(h: HANDLE, m: *mut u32) -> i32;
    fn SetConsoleMode(h: HANDLE, m: u32) -> i32;
    fn SetConsoleCtrlHandler(f: Option<extern "system" fn(u32) -> i32>, add: i32) -> i32;
}

#[link(name = "winmm")]
extern "system" {
    fn PlaySoundW(sound: *const u16, hmod: isize, flags: u32) -> i32;
}

const SND_ASYNC: u32 = 0x0001;
const SND_NODEFAULT: u32 = 0x0002;
const SND_FILENAME: u32 = 0x0002_0000;

extern "system" fn on_ctrl(_sig: u32) -> i32 {
    STOP.store(true, Ordering::SeqCst);
    1
}

const RAMP: &[u8] = b" .:-=+*#%@";
const ALT_ON: &[u8] = b"\x1b[?1049h\x1b[?25l\x1b[2J";
const ALT_OFF: &[u8] = b"\x1b[0m\x1b[?25h\x1b[?1049l";

fn console_size() -> (usize, usize) {
    unsafe {
        let mut info = ConsoleInfo {
            size: Coord { x: 0, y: 0 },
            cursor: Coord { x: 0, y: 0 },
            attrs: 0,
            window: SmallRect { left: 0, top: 0, right: 0, bottom: 0 },
            max_window: Coord { x: 0, y: 0 },
        };
        let h = GetStdHandle(0xFFFF_FFF5); // STD_OUTPUT_HANDLE (-11)
        if GetConsoleScreenBufferInfo(h, &mut info) != 0 {
            let w = (info.window.right - info.window.left + 1) as usize;
            let hh = (info.window.bottom - info.window.top + 1) as usize;
            if w > 10 && hh > 5 {
                return (w, hh);
            }
        }
    }
    (110, 32)
}

fn setup_console() {
    unsafe {
        let h = GetStdHandle(0xFFFF_FFF5);
        let mut mode: u32 = 0;
        if GetConsoleMode(h, &mut mode) != 0 {
            SetConsoleMode(h, mode | 0x0004); // ENABLE_VIRTUAL_TERMINAL_PROCESSING
        }
        SetConsoleCtrlHandler(Some(on_ctrl), 1);
    }
}

struct RawMode;

impl RawMode {
    fn enter() -> RawMode {
        let mut out = io::stdout();
        let _ = out.write_all(ALT_ON);
        let _ = out.flush();
        RawMode
    }
}

impl Drop for RawMode {
    fn drop(&mut self) {
        let mut out = io::stdout();
        let _ = out.write_all(ALT_OFF);
        let _ = out.flush();
    }
}

fn find_exe(name: &str) -> Option<String> {
    if let Ok(path) = env::var("PATH") {
        for dir in path.split(';') {
            if dir.is_empty() {
                continue;
            }
            let cand = format!("{}\\{}", dir.trim_end_matches('\\'), name);
            if fs::metadata(&cand).is_ok() {
                return Some(cand);
            }
        }
    }
    let local = format!("{}\\{}", exe_dir(), name);
    if fs::metadata(&local).is_ok() {
        return Some(local);
    }
    None
}

// ffmpeg может лежать где угодно: PATH, рядом с rick.exe или путь из ffmpeg.path
fn ffmpeg_path() -> Option<String> {
    if let Ok(p) = env::var("RICK_FFMPEG") {
        if fs::metadata(&p).is_ok() {
            return Some(p);
        }
    }
    if let Some(p) = find_exe("ffmpeg.exe") {
        return Some(p);
    }
    let cfg = format!("{}\\ffmpeg.path", exe_dir());
    if let Ok(s) = fs::read_to_string(&cfg) {
        for line in s.lines() {
            let line = line.trim().trim_start_matches('\u{feff}').trim_matches('"');
            if !line.is_empty() && fs::metadata(line).is_ok() {
                return Some(line.to_string());
            }
        }
    }
    None
}

fn sibling(ffmpeg: &str, name: &str) -> Option<String> {
    let dir = match ffmpeg.rfind('\\') {
        Some(i) => &ffmpeg[..i],
        None => return None,
    };
    let p = format!("{}\\{}", dir, name);
    if fs::metadata(&p).is_ok() {
        Some(p)
    } else {
        None
    }
}

fn exe_dir() -> String {
    let p = env::current_exe().unwrap_or_default();
    p.parent()
        .map(|x| x.to_string_lossy().to_string())
        .unwrap_or_else(|| ".".to_string())
}

fn probe_video(ffprobe: &str, path: &str) -> (f32, f32, f32) {
    let out = Command::new(ffprobe)
        .args(&["-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "default=nw=1", path])
        .output();
    let mut dur = 0.0f32;
    let mut w = 0.0f32;
    let mut h = 0.0f32;
    if let Ok(o) = out {
        let text = String::from_utf8_lossy(&o.stdout);
        for line in text.lines() {
            let mut it = line.splitn(2, '=');
            let k = it.next().unwrap_or("");
            let v = it.next().unwrap_or("").trim();
            match k {
                "duration" => dur = v.parse().unwrap_or(0.0),
                "width" => w = v.parse().unwrap_or(0.0),
                "height" => h = v.parse().unwrap_or(0.0),
                _ => {}
            }
        }
    }
    if w < 1.0 || h < 1.0 {
        w = 4.0;
        h = 3.0;
    }
    (dur, w, h)
}

fn fit(cols: usize, rows: usize, blocks: bool, vw: f32, vh: f32, cover: bool)
       -> (usize, usize, usize, usize) {
    let (max_w, max_h, eff_h) = if blocks {
        (cols, rows * 2, vh)
    } else {
        (cols, rows, vh / 2.0)
    };
    let sx = max_w as f32 / vw;
    let sy = max_h as f32 / eff_h;
    // cover — заполняем весь экран с обрезкой, contain — вписываем целиком с полями
    let s = if cover {
        if sx > sy { sx } else { sy }
    } else {
        if sx < sy { sx } else { sy }
    };
    let mut w = (vw * s).round() as usize;
    let mut h = (eff_h * s).round() as usize;
    if w < 2 { w = 2; }
    if h < 2 { h = 2; }
    if blocks && h % 2 == 1 { h += 1; }
    if cover {
        if w < max_w { w = max_w; }
        if h < max_h { h = max_h; }
    } else if h > max_h {
        h = max_h;
    }
    (w, h, max_w, max_h)
}

struct Encoder {
    w: usize,
    h: usize,
    blocks: bool,
    luma_target: f32,
    fg: HashMap<u32, Vec<u8>>,
    bg: HashMap<u32, Vec<u8>>,
}

fn box_blur(src: &[f32], w: usize, h: usize, r: usize) -> Vec<f32> {
    let mut tmp = vec![0f32; w * h];
    let mut out = vec![0f32; w * h];
    for y in 0..h {
        let row = y * w;
        let mut lo = 0usize;
        let mut hi = 0usize;
        let mut sum = 0f32;
        for x in 0..w {
            let want_hi = if x + r < w - 1 { x + r } else { w - 1 };
            while hi <= want_hi {
                sum += src[row + hi];
                hi += 1;
            }
            let want_lo = if x > r { x - r } else { 0 };
            while lo < want_lo {
                sum -= src[row + lo];
                lo += 1;
            }
            tmp[row + x] = sum / (hi - lo) as f32;
        }
    }
    for x in 0..w {
        let mut lo = 0usize;
        let mut hi = 0usize;
        let mut sum = 0f32;
        for y in 0..h {
            let want_hi = if y + r < h - 1 { y + r } else { h - 1 };
            while hi <= want_hi {
                sum += tmp[hi * w + x];
                hi += 1;
            }
            let want_lo = if y > r { y - r } else { 0 };
            while lo < want_lo {
                sum -= tmp[lo * w + x];
                lo += 1;
            }
            out[y * w + x] = sum / (hi - lo) as f32;
        }
    }
    out
}

impl Encoder {
    fn new(w: usize, h: usize, blocks: bool) -> Encoder {
        Encoder {
            w, h, blocks,
            luma_target: if blocks { 0.0 } else { 205.0 },
            fg: HashMap::with_capacity(4096),
            bg: HashMap::with_capacity(4096),
        }
    }

    fn tone(&self, r: u8, g: u8, b: u8) -> (u8, u8, u8) {
        if self.luma_target <= 0.0 {
            return (r, g, b);
        }
        let l = 0.299 * r as f32 + 0.587 * g as f32 + 0.114 * b as f32;
        let mut k = self.luma_target / if l < 1.0 { 1.0 } else { l };
        if k > 4.0 { k = 4.0; }
        let f = |v: u8| -> u8 {
            let x = v as f32 * k;
            if x > 255.0 { 255 } else { x as u8 }
        };
        (f(r), f(g), f(b))
    }

    fn fg_seq(&mut self, r: u8, g: u8, b: u8) -> Vec<u8> {
        let key = ((r as u32) >> 3) << 10 | ((g as u32) >> 3) << 5 | ((b as u32) >> 3);
        if let Some(v) = self.fg.get(&key) {
            return v.clone();
        }
        let seq = format!("\x1b[38;2;{};{};{}m", (r & 0xF8) | 4, (g & 0xF8) | 4, (b & 0xF8) | 4)
            .into_bytes();
        self.fg.insert(key, seq.clone());
        seq
    }

    fn bg_seq(&mut self, r: u8, g: u8, b: u8) -> Vec<u8> {
        let key = ((r as u32) >> 3) << 10 | ((g as u32) >> 3) << 5 | ((b as u32) >> 3);
        if let Some(v) = self.bg.get(&key) {
            return v.clone();
        }
        let seq = format!("\x1b[48;2;{};{};{}m", (r & 0xF8) | 4, (g & 0xF8) | 4, (b & 0xF8) | 4)
            .into_bytes();
        self.bg.insert(key, seq.clone());
        seq
    }

    fn rows_ascii(&mut self, buf: &[u8], out: &mut Vec<u8>) {
        let w = self.w;
        let h = self.h;
        let n = RAMP.len() as f32 - 1.0;
        out.clear();
        out.extend_from_slice(b"\x1b[H");

        // яркость кадра + локальный контраст (дешёвый аналог CLAHE):
        // unsharp по размытой копии вытягивает лицо из текстуры кирпича
        let total = w * h;
        let mut luma = vec![0f32; total];
        for i in 0..total {
            let p = i * 3;
            luma[i] = 0.299 * buf[p] as f32 + 0.587 * buf[p + 1] as f32 + 0.114 * buf[p + 2] as f32;
        }
        let blur = box_blur(&luma, w, h, 5);
        let mut lo = 255.0f32;
        let mut hi = 0.0f32;
        for i in 0..total {
            let v = luma[i] + 1.15 * (luma[i] - blur[i]) + (blur[i] - 128.0) * 0.15;
            luma[i] = v;
            if v < lo { lo = v; }
            if v > hi { hi = v; }
        }
        if hi - lo < 25.0 { lo = 0.0; hi = 255.0; }
        let scale = 255.0 / if hi - lo < 1.0 { 1.0 } else { hi - lo };

        let mut cur: Option<Vec<u8>> = None;
        for y in 0..h {
            for x in 0..w {
                let p = (y * w + x) * 3;
                let (r, g, b) = (buf[p], buf[p + 1], buf[p + 2]);
                let mut v = (luma[y * w + x] - lo) * scale;
                if v < 0.0 { v = 0.0; }
                if v > 255.0 { v = 255.0; }
                let idx = (v / 255.0 * n + 0.5) as usize;
                let idx = if idx > n as usize { n as usize } else { idx };
                if idx == 0 {
                    out.push(b' ');
                    continue;
                }
                let (tr, tg, tb) = self.tone(r, g, b);
                let seq = self.fg_seq(tr, tg, tb);
                let same = match &cur {
                    Some(c) => *c == seq,
                    None => false,
                };
                if !same {
                    out.extend_from_slice(&seq);
                    cur = Some(seq);
                }
                out.push(RAMP[idx]);
            }
            out.extend_from_slice(b"\x1b[0m\r\n");
        }
    }

    fn rows_blocks(&mut self, buf: &[u8], out: &mut Vec<u8>) {
        let w = self.w;
        out.clear();
        out.extend_from_slice(b"\x1b[H");
        let mut y = 0;
        while y + 1 < self.h {
            for x in 0..w {
                let i = (y * w + x) * 3;
                let j = ((y + 1) * w + x) * 3;
                let (tr, tg, tb) = (buf[i], buf[i + 1], buf[i + 2]);
                let (br, bg_, bb) = (buf[j], buf[j + 1], buf[j + 2]);
                let near = (tr as i32 - br as i32).abs() < 12
                    && (tg as i32 - bg_ as i32).abs() < 12
                    && (tb as i32 - bb as i32).abs() < 12;
                if near {
                    let s = self.bg_seq(tr, tg, tb);
                    out.extend_from_slice(&s);
                    out.push(b' ');
                } else {
                    let a = self.fg_seq(tr, tg, tb);
                    let b2 = self.bg_seq(br, bg_, bb);
                    out.extend_from_slice(&a);
                    out.extend_from_slice(&b2);
                    out.extend_from_slice("\u{2580}".as_bytes());
                }
            }
            out.extend_from_slice(b"\x1b[0m\r\n");
            y += 2;
        }
    }
}

fn play_video(clip: &str, fps: u32, blocks: bool, width: usize, no_audio: bool,
              duration: f32, cover: bool) -> i32 {
    let ffmpeg = match ffmpeg_path() {
        Some(p) => p,
        None => {
            eprintln!("ffmpeg не найден (нет в PATH, рядом с rick.exe или в ffmpeg.path)");
            return 1;
        }
    };
    let ffprobe = sibling(&ffmpeg, "ffprobe.exe")
        .or_else(|| find_exe("ffprobe.exe"))
        .unwrap_or_default();
    let (dur, vw, vh) = if ffprobe.is_empty() {
        (0.0, 4.0, 3.0)
    } else {
        probe_video(&ffprobe, clip)
    };

    let (mut cols, rows) = console_size();
    if width > 0 {
        cols = width;
    }
    let (w, h, cw, ch) = fit(cols, rows, blocks, vw, vh, cover);

    let vf = if cover {
        // заполняем экран целиком: масштабируем «внахлёст» и обрезаем по центру
        format!("fps={},scale={}:{}:flags=lanczos,crop={}:{}", fps, w, h, cw, ch)
    } else {
        format!(
            "fps={},scale={}:{}:flags=lanczos,pad={}:{}:(ow-iw)/2:(oh-ih)/2:black",
            fps, w, h, cw, ch
        )
    };

    let mut child: Child = match Command::new(&ffmpeg)
        .args(&["-hide_banner", "-loglevel", "error", "-i", clip, "-an", "-vf", &vf,
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            eprintln!("не удалось запустить ffmpeg: {}", e);
            return 1;
        }
    };

    let ffplay_path = if no_audio {
        None
    } else {
        sibling(&ffmpeg, "ffplay.exe").or_else(|| find_exe("ffplay.exe"))
    };
    let mut audio: Option<Child> = None;
    let mut audio_started = false;

    let mut stdout = child.stdout.take().unwrap();
    let frame_bytes = cw * ch * 3;
    let mut buf = vec![0u8; frame_bytes];
    let mut frame_out: Vec<u8> = Vec::with_capacity(frame_bytes);
    let mut enc = Encoder::new(cw, ch, blocks);
    let _raw = RawMode::enter();

    let start = Instant::now();
    let step = 1.0f64 / fps as f64;
    let mut shown: u32 = 0;
    let mut sink = io::stdout();

    loop {
        if STOP.load(Ordering::SeqCst) {
            break;
        }
        match stdout.read_exact(&mut buf) {
            Ok(()) => {}
            Err(_) => break,
        }
        let now = start.elapsed().as_secs_f64();
        let target = shown as f64 * step;
        if now - target > 0.30 {
            shown += 1;
            continue;
        }
        if target > now {
            let d = target - now;
            if d > 0.001 {
                std::thread::sleep(Duration::from_secs_f64(d));
            }
        }
        if blocks {
            enc.rows_blocks(&buf, &mut frame_out);
        } else {
            enc.rows_ascii(&buf, &mut frame_out);
        }
        let _ = sink.write_all(&frame_out);
        let _ = sink.flush();

        // звук стартует после первого кадра — меньше расхождения с картинкой
        if !audio_started {
            audio_started = true;
            if let Some(fp) = &ffplay_path {
                match Command::new(fp)
                    .args(&["-nodisp", "-autoexit", "-loglevel", "quiet", "-infbuf", clip])
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                {
                    Ok(c) => audio = Some(c),
                    Err(_) => eprintln!("не удалось запустить ffplay — играю без звука"),
                }
            }
        }

        shown += 1;
        let t = shown as f64 * step;
        if duration > 0.0 && t >= duration as f64 {
            break;
        }
        let _ = dur;
    }

    let _ = child.kill();
    if let Some(mut a) = audio {
        let _ = a.kill();
    }
    0
}

fn play_anim(path: &str, fps: u32, loops: u32, no_audio: bool) -> i32 {
    let data = match fs::read(path) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("не читается {}: {}", path, e);
            return 1;
        }
    };
    let mut frames: Vec<(usize, usize)> = Vec::new();
    let mut i = 0usize;
    while i + 4 <= data.len() {
        let len = u32::from_le_bytes([data[i], data[i + 1], data[i + 2], data[i + 3]]) as usize;
        i += 4;
        if len == 0 || i + len > data.len() {
            break;
        }
        frames.push((i, len));
        i += len;
    }
    if frames.is_empty() {
        eprintln!("анимация пустая или повреждена");
        return 1;
    }

    let _raw = RawMode::enter();
    let mut sink = io::stdout();

    // звук без ffmpeg: winmm.PlaySound играет WAV рядом с rick.exe
    let wav = format!("{}\\rick.wav", exe_dir());
    let has_wav = !no_audio && fs::metadata(&wav).is_ok();
    let wav_wide: Vec<u16> = wav.encode_utf16().chain(std::iter::once(0)).collect();
    let mut sound_on = false;

    let step = 1.0f64 / if fps == 0 { 18 } else { fps } as f64;
    for _ in 0..loops.max(1) {
        if has_wav {
            // на каждом повторе перезапускаем звук с начала
            let ok = unsafe {
                PlaySoundW(wav_wide.as_ptr(), 0, SND_FILENAME | SND_ASYNC | SND_NODEFAULT)
            };
            sound_on = ok != 0;
        }
        let sw = Instant::now();
        for (n, (idx, len)) in frames.iter().enumerate() {
            if STOP.load(Ordering::SeqCst) {
                if sound_on {
                    unsafe { PlaySoundW(std::ptr::null(), 0, 0) };
                }
                return 0;
            }
            let _ = sink.write_all(&data[*idx..*idx + *len]);
            let _ = sink.flush();
            let target = (n as f64 + 1.0) * step;
            let elapsed = sw.elapsed().as_secs_f64();
            if target > elapsed {
                std::thread::sleep(Duration::from_secs_f64(target - elapsed));
            }
        }
    }
    if sound_on {
        unsafe { PlaySoundW(std::ptr::null(), 0, 0) };
    }
    0
}

fn main() {
    setup_console();
    let args: Vec<String> = env::args().skip(1).collect();

    let mut fps: u32 = 30;
    let mut fps_given = false;
    let mut mode_blocks = true;
    let mut width: usize = 0;
    let mut no_audio = false;
    let mut loops: u32 = 2;
    let mut duration: f32 = 0.0;
    let mut target: Option<String> = None;
    let mut force_anim = false;
    let mut force_video = false;
    let mut cover = true;

    let mut i = 0;
    while i < args.len() {
        let a = &args[i];
        match a.as_str() {
            "play" => force_video = true,
            "anim" => force_anim = true,
            "--anim" => force_anim = true,
            "--fps" => {
                i += 1;
                fps_given = true;
                fps = args.get(i).and_then(|v| v.parse().ok()).unwrap_or(30);
            }
            "--mode" => {
                i += 1;
                mode_blocks = args.get(i).map(|v| v == "blocks").unwrap_or(true);
            }
            "--width" => { i += 1; width = args.get(i).and_then(|v| v.parse().ok()).unwrap_or(0); }
            "--loops" => { i += 1; loops = args.get(i).and_then(|v| v.parse().ok()).unwrap_or(2); }
            "--duration" => { i += 1; duration = args.get(i).and_then(|v| v.parse().ok()).unwrap_or(0.0); }
            "--no-audio" => no_audio = true,
            "--fit" => {
                i += 1;
                cover = args.get(i).map(|v| v != "contain").unwrap_or(true);
            }
            "--blocks" => mode_blocks = true,
            "--help" | "-h" => {
                println!("rick.exe [play|anim] <file> [--fps N] [--mode ascii|blocks] [--width N] [--no-audio] [--loops N]");
                std::process::exit(0);
            }
            other => target = Some(other.to_string()),
        }
        i += 1;
    }

    let code = match target {
        Some(t) => {
            if force_anim || (!force_video && t.to_lowercase().ends_with(".dat")) {
                play_anim(&t, if fps_given { fps } else { 18 }, loops, no_audio)
            } else {
                play_video(&t, fps, mode_blocks, width, no_audio, duration, cover)
            }
        }
        None => {
            // авто: клип из cache\ рядом с exe, иначе встроенная анимация
            let dir = exe_dir();
            let anim = format!("{}\\rick.dat", dir);
            if force_anim {
                if fs::metadata(&anim).is_ok() {
                    play_anim(&anim, if fps_given { fps } else { 18 }, loops, no_audio)
                } else {
                    eprintln!("нет rick.dat рядом с rick.exe");
                    1
                }
            } else {
                let mut clip: Option<String> = None;
                if let Ok(rd) = fs::read_dir(format!("{}\\cache", dir)) {
                    for entry in rd.flatten() {
                        let p = entry.path();
                        let name = p.to_string_lossy().to_lowercase();
                        if name.ends_with(".mp4") {
                            clip = Some(p.to_string_lossy().to_string());
                            break;
                        }
                    }
                }
                if let (Some(c), Some(_)) = (&clip, ffmpeg_path()) {
                    play_video(c, fps, mode_blocks, width, no_audio, duration, cover)
                } else if fs::metadata(&anim).is_ok() {
                    play_anim(&anim, 18, loops, no_audio)
                } else {
                    eprintln!("нет ни cache\\*.mp4, ни rick.dat рядом с rick.exe");
                    1
                }
            }
        }
    };
    std::process::exit(code);
}
