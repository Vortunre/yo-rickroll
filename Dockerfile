# Запуск без установки:  docker run --rm -it rickroll
# Скачивание клипа с RuTube:  docker run --rm -it rickroll --duration 60
FROM alpine:3.20

RUN apk add --no-cache python3 ffmpeg

WORKDIR /app
COPY rick.py rick.dat /app/

ENTRYPOINT ["python3", "/app/rick.py"]
CMD ["--anim"]
