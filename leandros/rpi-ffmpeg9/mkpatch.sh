#!/bin/sh
# Regenerates rpi-ffmpeg-9.1.patch: the jc-kynesim/rpi-ffmpeg test/9.0.3/main change set (3d2e4f437aa9) rebased onto
# FFmpeg n9.1. Conflicts are hand-resolved ("keep both"); the SAND pixel formats are moved to just before
# AV_PIX_FMT_NB so the values of upstream formats do not shift (ABI with Alpine's 9.1 headers).
# This script documents the recipe; the conflict resolution is manual (see the header of each step).
set -eu
git clone --depth 1 -b n9.1 https://github.com/FFmpeg/FFmpeg.git ff && cd ff
git fetch --depth 1 origin tag n9.0.3
git remote add rpi https://github.com/jc-kynesim/rpi-ffmpeg.git
git fetch --shallow-since=2026-03-01 rpi test/9.0.3/main:rpi903
git diff n9.0.3 rpi903 > ../rpi-9.0.3.patch
git checkout -B rpi91 n9.1
git apply --3way ../rpi-9.0.3.patch || true
# Manual: configure (libcurl+libudev; cuarray+v4l2request hwaccel deps), libavcodec/hwaccels.h, hwconfig.h,
# hevc/hevcdec.c (keep both, add the missing #endif between the two #if blocks), tests/checkasm/checkasm.c
# (keep .uninit = checkasm_uninit_tx and add rpi_sand), tests/ref/fate/imgutils.
# Then move the "RPI" pixfmt block in libavutil/pixfmt.h to just before AV_PIX_FMT_NB.
echo "resolve conflicts, then: git add -A && git diff --cached n9.1 > ../rpi-ffmpeg-9.1.patch"
