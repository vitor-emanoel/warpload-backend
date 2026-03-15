#!/usr/bin/env bash
# Instala o FFmpeg via pip (binario pre-compilado, nao precisa de root)
pip install imageio[ffmpeg]

# Instala as dependencias do projeto
pip install -r requirements.txt