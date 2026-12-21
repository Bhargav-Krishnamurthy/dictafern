"""Render the app's waveform icon with Cocoa."""
import struct
from AppKit import NSImage, NSColor, NSBezierPath, NSBitmapImageRep, NSBitmapImageFileTypePNG, NSGradient


def make_icon(destination):
    chunks = []
    for kind, n in zip((b"icp4", b"icp5", b"icp6", b"ic07", b"ic08", b"ic09", b"ic10"),
                       (16, 32, 64, 128, 256, 512, 1024)):
        image = NSImage.alloc().initWithSize_((n, n))
        image.lockFocus()
        def color(r, g, b):
            return NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1)
        def pill(x, y, w, h, radius):
            return NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                ((x*n, y*n), (w*n, h*n)), radius*n, radius*n)
        fill = NSGradient.alloc().initWithStartingColor_endingColor_(
            color(.13, .12, .41), color(.37, .27, .93))
        fill.drawInBezierPath_angle_(pill(.07, .07, .86, .86, .20), 65)
        for index, height in enumerate((.16, .35, .55, .28, .44, .19)):
            color(.40, 1, .86).set() if index == 2 else NSColor.whiteColor().set()
            pill(.211 + index*.102, .5-height/2, .068, height, .034).fill()
        bitmap = NSBitmapImageRep.alloc().initWithFocusedViewRect_(((0, 0), (n, n)))
        image.unlockFocus()
        pixels = bitmap.pixelsWide()
        png = bytes(bitmap.representationUsingType_properties_(NSBitmapImageFileTypePNG, {}))
        if pixels == n:
            chunks.append(struct.pack(">4sI", kind, len(png)+8) + png)
    assert chunks
    data = b"".join(chunks)
    destination.write_bytes(struct.pack(">4sI", b"icns", len(data)+8) + data)
