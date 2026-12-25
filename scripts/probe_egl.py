"""Exercise a one-pixel OpenGL ES pbuffer on a headless EGL display."""

import json
import sys
from ctypes import (
    CDLL,
    CFUNCTYPE,
    POINTER,
    byref,
    c_char_p,
    c_float,
    c_int,
    c_ubyte,
    c_uint,
    c_void_p,
)

EGL_NONE = 0x3038
EGL_PLATFORM_DEVICE_EXT = 0x313F
EGL_PLATFORM_SURFACELESS_MESA = 0x31DD


def render(display, bind):
    """Return the renderer name after checking an actual pixel readback."""
    if not display:
        raise RuntimeError("EGL platform display unavailable")
    initialize = bind("eglInitialize", c_uint, c_void_p, c_void_p, c_void_p)
    if not initialize(display, None, None):
        raise RuntimeError("eglInitialize failed")
    try:
        # Require a pbuffer config with 8-bit RGB and OpenGL ES 2 support.
        attrs = (c_int * 11)(
            0x3033, 1, 0x3040, 4, 0x3024, 8, 0x3023, 8, 0x3022, 8, EGL_NONE
        )
        config, count = c_void_p(), c_int()
        choose = bind(
            "eglChooseConfig",
            c_uint,
            c_void_p,
            POINTER(c_int),
            POINTER(c_void_p),
            c_int,
            POINTER(c_int),
        )
        if (
            not choose(display, attrs, byref(config), 1, byref(count))
            or not count.value
        ):
            raise RuntimeError("No OpenGL ES pbuffer config")
        if not bind("eglBindAPI", c_uint, c_uint)(0x30A0):  # EGL_OPENGL_ES_API
            raise RuntimeError("eglBindAPI failed")
        create_surface = bind(
            "eglCreatePbufferSurface", c_void_p, c_void_p, c_void_p, POINTER(c_int)
        )
        surface = create_surface(
            display, config, (c_int * 5)(0x3057, 1, 0x3056, 1, EGL_NONE)
        )
        create_context = bind(
            "eglCreateContext", c_void_p, c_void_p, c_void_p, c_void_p, POINTER(c_int)
        )
        context = create_context(
            display, config, None, (c_int * 3)(0x3098, 2, EGL_NONE)
        )
        make_current = bind(
            "eglMakeCurrent", c_uint, c_void_p, c_void_p, c_void_p, c_void_p
        )
        if (
            not surface
            or not context
            or not make_current(display, surface, surface, context)
        ):
            raise RuntimeError("Could not make a pbuffer context current")
        try:
            bind("glClearColor", None, c_float, c_float, c_float, c_float)(1, 0, 1, 1)
            bind("glClear", None, c_uint)(0x4000)  # GL_COLOR_BUFFER_BIT
            pixel = (c_ubyte * 4)()
            read_pixels = bind(
                "glReadPixels",
                None,
                c_int,
                c_int,
                c_int,
                c_int,
                c_uint,
                c_uint,
                c_void_p,
            )
            read_pixels(0, 0, 1, 1, 0x1908, 0x1401, pixel)  # GL_RGBA, GL_UNSIGNED_BYTE
            if list(pixel) != [255, 0, 255, 255]:
                raise RuntimeError("Unexpected pixel readback")
            name = bind("glGetString", c_char_p, c_uint)(0x1F01)  # GL_RENDERER
            if not name:
                raise RuntimeError("OpenGL ES renderer name unavailable")
            return name.decode(errors="replace")
        finally:
            make_current(display, None, None, None)
    finally:
        # Terminating an EGL display releases its contexts and surfaces.
        bind("eglTerminate", c_uint, c_void_p)(display)


def probe(backend):
    egl = CDLL("libEGL.so.1")
    lookup = egl.eglGetProcAddress
    lookup.argtypes = [c_char_p]
    lookup.restype = c_void_p

    def bind(name, result, *args):
        address = lookup(name.encode("ascii"))
        if not address:
            raise RuntimeError(f"{name} unavailable")
        return CFUNCTYPE(result, *args)(address)

    platform_display = bind(
        "eglGetPlatformDisplayEXT", c_void_p, c_uint, c_void_p, c_void_p
    )
    if backend == "surfaceless":
        renderer = render(
            platform_display(EGL_PLATFORM_SURFACELESS_MESA, None, None), bind
        )
        if not renderer.lower().startswith(("llvmpipe", "softpipe", "swrast")):
            raise RuntimeError(f"Software renderer not confirmed: {renderer}")
        return {"renderer": renderer}

    query = bind("eglQueryDevicesEXT", c_uint, c_int, POINTER(c_void_p), POINTER(c_int))
    count = c_int()
    if not query(0, None, byref(count)) or not count.value:
        raise RuntimeError("No EGL devices found")
    devices = (c_void_p * count.value)()
    if not query(len(devices), devices, byref(count)):
        raise RuntimeError("Could not enumerate EGL devices")
    results = []
    for device in devices[: count.value]:
        try:
            renderer = render(
                platform_display(EGL_PLATFORM_DEVICE_EXT, device, None), bind
            )
            results.append({"renderer": renderer})
        except RuntimeError as error:
            results.append({"error": str(error)})
    return results


if __name__ == "__main__":
    try:
        print(json.dumps(probe(sys.argv[1])))
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
