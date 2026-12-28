#!/bin/bash
# 生成真机测试用的视频和录音，内容全部由 ffmpeg 6 合成。用法：build_samples.sh
set -e
cd "$(dirname "$0")/assets"
run() { ffmpeg -v error -y -fflags +bitexact "$@"; }

# 六种颜色各一秒，左上角有白块。文件里写明要转 90 度，像竖着拍的视频。
colors=""
for color in red lime blue yellow magenta cyan; do colors+="color=$color:s=320x180:r=10:d=1[$color];"; done
run -filter_complex "$colors[red][lime][blue][yellow][magenta][cyan]concat=n=6,drawbox=w=80:h=60:color=white:t=fill,format=yuv420p" \
    -c:v libx264 -crf 18 -map_metadata -1 flat.mp4
run -display_rotation 90 -i flat.mp4 -c copy -map_metadata -1 turned.mp4
rm flat.mp4

# 440 赫兹的音，存成常见的几种格式。wav 是 8 千赫、24 位、单声道，其余是 48 千赫、双声道。
tone=(-f lavfi -i "sine=440:r=48000:d=2,aformat=channel_layouts=stereo,volume=2")
run "${tone[@]}" -c:a aac -b:a 64k tone.m4a
run "${tone[@]}" -c:a libmp3lame -b:a 64k tone.mp3
run "${tone[@]}" -c:a libopus -b:a 32k tone.ogg
run "${tone[@]}" -c:a flac -sample_fmt s16 tone.flac
run -f lavfi -i "sine=440:r=8000:d=2,volume=2" -c:a pcm_s24le tone.wav

# 半分钟的竖屏视频，用来量用时：示例海报慢慢移过去，配自带的那段合成语音，放几遍凑够时长。
app=../../../../app/src
run -loop 1 -framerate 30 -i "$app/test/resources/journey/poster.jpg" -stream_loop -1 -i "$app/main/assets/sample/voice.wav" -t 30 \
    -vf "scale=-2:1920,crop=1080:1920:(in_w-out_w)*t/30:0,format=yuv420p" -c:v libx264 -preset slow -crf 30 -c:a aac -b:a 64k -map_metadata -1 clip.mp4
