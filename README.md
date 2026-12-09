# ё — рикролл в символах для командной строки

Набираешь `ё` — в терминале играет Rick Astley, кадр за кадром перерисованный
символами, с цветом и звуком. Работает в Windows, Linux, macOS и в Docker.

![кадры](docs/preview.png)

## Установка одной командой (Windows, без интернета не нужен только первый шаг)

```powershell
$p="$env:TEMP\rickroll"; iwr -useb https://github.com/Vortunre/yo-rickroll/releases/latest/download/rickroll-mini.zip -OutFile "${p}.zip"; Expand-Archive "${p}.zip" $p -Force; & "$p\run.cmd"
```

Скачивает 0.9 МБ, распаковывает в `%TEMP%` и сразу играет — ни Python, ни ffmpeg не нужны.
Для полного видео со звуком возьми `rickroll-full.zip` (224 МБ) из [Releases](https://github.com/Vortunre/yo-rickroll/releases/latest).

## Быстрый старт

### Windows

```bat
git clone https://github.com/Vortunre/yo-rickroll.git
cd yo-rickroll
install.cmd
```

Открой новое окно консоли и введи `ё`. Установщик кладёт всё в
`%LOCALAPPDATA%\Rickroll` и добавляет папку в `PATH` пользователя.

### Linux / macOS

```sh
git clone https://github.com/Vortunre/yo-rickroll.git
cd yo-rickroll
./install.sh          # ставит ~/.local/bin/ё и ~/.local/bin/rick
ё --anim              # офлайн-анимация, без сети и ffmpeg
```

### Docker

```sh
docker build -t rickroll .
docker run --rm -it rickroll              # встроенная анимация
docker run --rm -it rickroll --duration 60 # скачать и проиграть клип
```

### Без установки

```sh
python3 rick.py           # скачает клип с RuTube и проиграет
python3 rick.py --anim    # офлайн-анимация из rick.dat
```

### Перенос на другой компьютер (без интернета и без Python)

В релизах лежат два архива:

| Архив | Размер | Что внутри |
|---|---|---|
| `rickroll-mini.zip` | ~1 МБ | `rick.exe` + `rick.dat` → 12-секундная анимация, ничего не требует |
| `rickroll-full.zip` | ~215 МБ | + `ffmpeg`/`ffplay`/`ffprobe` + скачанный клип → полное видео со звуком |

```bat
:: 1) распаковать архив, например в C:\rickroll
:: 2) один раз поставить команду в PATH
C:\rickroll\install.cmd
:: 3) открыть новое окно консоли
ё
```

Без установки хватает двойного клика по `ё.cmd` в распакованной папке.

Если Windows SmartScreen ругается на скачанный `rick.exe` (файл без подписи):
правый клик по архиву → Свойства → **Разблокировать**, либо

```powershell
Unblock-File .\rick.exe
```

## Что нужно

| Путь | Требования | Что даёт |
|---|---|---|
| `rick.exe` (Rust, Windows) | ничего | видео и анимацию, ~330 КБ, 60 к/с |
| `rick.py` (Python 3.9+) | ffmpeg для видео | скачивание с RuTube + проигрывание |
| `rick.dat` | ничего | 12-секундная ANSI-анимация офлайн |
| Докер | docker | всё сразу, в любом месте |

`rick.exe` собирается из `src/rick.rs` (только std, без крейтов):

```bat
build.cmd            :: Windows
rustc -O -o rick.exe src/rick.rs
```

## Как это работает

```
RuTube API ──► m3u8 (HLS) ──► ffmpeg ──► rgb24 кадры ──► символы ──► ANSI ──► консоль
```

1. `https://rutube.ru/api/play/options/<id>/?format=json` отдаёт ссылку на HLS-плейлист.
2. `ffmpeg -c copy` вырезает первые N секунд в `cache/`.
3. `ffmpeg -f rawvideo -pix_fmt rgb24` отдаёт кадры нужного размера.
4. Яркость пикселя → символ из рампы `" .:-=+*#%@"`, локальный контраст
   (unsharp в `rick.exe`, CLAHE в `rick.py`) вытягивает лицо из текстуры стены,
   цвет пикселя → ANSI truecolor с подтяжкой по яркости.
5. Кадры печатаются по таймеру в альтернативный экран; `Ctrl+C` возвращает всё назад.

## Качество

По умолчанию — полублоки (`▀`, 2 пикселя на клетку), 30 к/с и **кадр на весь экран**
(`--fit cover`: масштаб «внахлёст» + центральная обрезка, никаких чёрных полей).
Хочется видеть кадр целиком, с полями — `--fit contain`. Чистые символы — `--mode ascii`.

![сравнение режимов](docs/quality.png)

*сверху — `--mode blocks` (по умолчанию), снизу — `--mode ascii`; один и тот же кадр*

![cover против contain](docs/fit.png)

*слева — `--fit cover` (заполняет экран), справа — `--fit contain` (поля по бокам)*

Звук: в видео-режиме играет `ffplay` на клипе, в офлайн-анимации — `rick.wav`
рядом с `rick.exe` через `winmm.PlaySound` (без ffmpeg). Нет файла — просто тишина.

## Флаги

```bat
ё                        :: полублоки + 30 к/с + кадр на весь экран (по умолчанию)
ё --fit contain          :: вписать кадр целиком, с чёрными полями
ё --mode ascii           :: чистые символы " .:-=+*#%@"
ё --fps 60 --width 160   :: быстрее и шире
ё --duration 30          :: только первые 30 секунд
ё --no-audio             :: без звука
ё --anim                 :: офлайн-анимация (rick.dat) со звуком из rick.wav
ё --loops 3              :: сколько раз повторить анимацию
ё --help
```

`rick.py` дополнительно умеет: `-u <ссылка|id>` (другое видео), `--start`,
`--clip-seconds`, `--snapshot out.txt --at 8` (один кадр символами),
`--export anim.dat` (собрать свою офлайн-анимацию), `--redownload`.

## Файлы

| Файл | Что |
|---|---|
| `rick.py` | скачивание с RuTube + плеер (Python, stdlib) |
| `src/rick.rs` | нативный плеер (Rust, std) |
| `rick.dat` | встроенная ANSI-анимация, 216 кадров |
| `ё.cmd`, `ё.bat`, `rick.cmd` | команда для Windows |
| `install.cmd`, `install.ps1`, `uninstall.ps1` | установка в Windows |
| `install.sh`, `uninstall.sh` | установка в Linux/macOS |
| `play.ps1` | запасной проигрыватель анимации на PowerShell |
| `Dockerfile` | образ «запусти где угодно» |

## Про права

Код — MIT. Видео принадлежит Rick Astley / Sony Music; репозиторий его не содержит —
`rick.py` скачивает поток с публичной страницы RuTube, а `rick.dat` — короткая
производная ASCII-анимация (пародия/пасхалка). Если правообладатель попросит —
файл уберём.
