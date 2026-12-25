"""Standalone Linux OpenGL renderer using an EGL framebuffer."""

import numpy as np

VERTEX = """
#version 330
in vec4 in_clip;
in vec2 in_uv;
in float in_shade;
out vec2 uv;
out float shade;
void main() {
    gl_Position = in_clip;
    uv = in_uv;
    shade = in_shade;
}
"""

FRAGMENT = """
#version 330
uniform sampler2D atlas;
in vec2 uv;
in float shade;
out vec4 color;
void main() {
    color = vec4(texture(atlas, uv).rgb * shade, 1.0);
}
"""


def rasterize(vertices, atlas, size):
    try:
        import moderngl
    except ImportError as error:
        raise RuntimeError(
            "GPU rendering requires the Linux renderer gpu extra."
        ) from error
    try:
        ctx = moderngl.create_standalone_context(require=330, backend="egl")
    except Exception as error:
        raise RuntimeError("Could not open a standalone EGL context.") from error
    try:
        texture = ctx.texture((atlas.shape[1], atlas.shape[0]), 3, atlas.tobytes())
        texture.filter = moderngl.NEAREST, moderngl.NEAREST
        texture.repeat_x = texture.repeat_y = False
        texture.use()
        color = ctx.texture(size, 4)
        depth = ctx.depth_texture(size)
        target = ctx.framebuffer(color_attachments=[color], depth_attachment=depth)
        target.use()
        target.clear(0, 0, 0, 0, depth=1)
        ctx.enable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        if len(vertices):
            program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
            buffer = ctx.buffer(vertices.tobytes())
            vao = ctx.vertex_array(
                program, [(buffer, "4f 2f 1f", "in_clip", "in_uv", "in_shade")]
            )
            vao.render(moderngl.TRIANGLES)
        width, height = size
        pixels = np.frombuffer(color.read(alignment=1), dtype=np.uint8).reshape(
            height, width, 4
        )
        distances = np.frombuffer(depth.read(alignment=1), dtype=np.float32).reshape(
            height, width
        )
        return pixels[::-1].copy(), distances[::-1].copy(), ctx.info["GL_RENDERER"]
    finally:
        ctx.release()
