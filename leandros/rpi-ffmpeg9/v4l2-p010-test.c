/* Host test of leandros-v4l2-p010.patch: a decoded single-plane NV12 or P010 buffer must give both pictures, as plain
 * memory and as a DRM PRIME descriptor. Run in a built, statically linked FFmpeg tree with --enable-libdrm --enable-v4l2-m2m:
 *   cc -I. $(pkg-config --cflags libdrm) -DHAVE_AV_CONFIG_H <this file> libavcodec/libavcodec.a libavutil/libavutil.a -ldrm -ludev -lm -lpthread
 */
#include "libavcodec/v4l2_buffers.c"
#include <stdio.h>

#define W 208
#define H 120

static int check(enum AVPixelFormat fmt, uint32_t v4l2, uint32_t drm, int stride, const char *name)
{
    static uint8_t mem[W * 2 * H * 3 / 2];
    V4L2m2mContext *s = av_mallocz(sizeof(*s));
    V4L2Context *ctx = &s->capture;
    V4L2Buffer buf = { .context = ctx, .num_planes = 1 };
    AVBufferRef *ref = av_buffer_alloc(1), *refs[1] = { ref };
    AVFrame *frame = av_frame_alloc();
    const AVDRMFrameDescriptor *d;
    int bad = 0;

    ctx->type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE;
    ctx->av_pix_fmt = fmt;
    ctx->format.type = ctx->type;
    ctx->format.fmt.pix_mp.width = W;
    ctx->format.fmt.pix_mp.height = H;
    ctx->format.fmt.pix_mp.pixelformat = v4l2;
    ctx->bufrefs = refs;
    buf.plane_info[0].mm_addr = mem;
    buf.plane_info[0].bytesperline = stride;
    buf.plane_info[0].length = stride * H * 3 / 2;

    if (v4l2_buffer_buf_to_swframe(frame, &buf) || frame->data[0] != mem ||
        frame->data[1] != mem + stride * H || frame->linesize[1] != stride) {
        printf("%s: memory frame: chroma at %p, stride %d\n", name, (void *)frame->data[1], frame->linesize[1]);
        bad = 1;
    }
    d = (const AVDRMFrameDescriptor *)v4l2_get_drm_frame(&buf);
    if (d->nb_layers != 1 || d->layers[0].format != drm || d->layers[0].nb_planes != 2 ||
        d->layers[0].planes[1].offset != stride * H || d->layers[0].planes[1].pitch != stride) {
        printf("%s: DRM frame: %d layers\n", name, d->nb_layers);
        bad = 1;
    }
    printf("%s: %s\n", name, bad ? "FAIL" : "PASS");
    return bad;   /* the process ends here: nothing is freed, the buffer has no real context */
}

int main(void)
{
    int bad = check(AV_PIX_FMT_NV12, V4L2_PIX_FMT_NV12, DRM_FORMAT_NV12, W, "NV12");
    bad |= check(AV_PIX_FMT_P010, V4L2_PIX_FMT_P010, DRM_FORMAT_P010, W * 2, "P010");
    return bad;
}
