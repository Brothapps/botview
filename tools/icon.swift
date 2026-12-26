// Dibuixa la icona de l'app: tres nodes connectats. Ús: icon <carpeta.iconset>
import AppKit

let out = CommandLine.arguments[1]
func color(_ h: Int) -> CGColor { CGColor(red: CGFloat(h >> 16 & 255) / 255, green: CGFloat(h >> 8 & 255) / 255, blue: CGFloat(h & 255) / 255, alpha: 1) }

func draw(_ px: Int) -> Data {
    let c = CGContext(data: nil, width: px, height: px, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    c.scaleBy(x: CGFloat(px) / 1024, y: CGFloat(px) / 1024)
    func box(_ r: CGRect, _ radius: CGFloat, _ h: Int) {
        c.setFillColor(color(h)); c.addPath(CGPath(roundedRect: r, cornerWidth: radius, cornerHeight: radius, transform: nil)); c.fillPath()
    }
    box(CGRect(x: 100, y: 100, width: 824, height: 824), 186, 0x161a2b)
    c.setLineWidth(38); c.setLineCap(.round)
    for (y, h) in [(CGFloat(690), 0x1769e0), (334, 0xffd23e)] {
        c.setStrokeColor(color(h)); c.move(to: CGPoint(x: 400, y: 512))
        c.addCurve(to: CGPoint(x: 610, y: y), control1: CGPoint(x: 520, y: 512), control2: CGPoint(x: 490, y: y)); c.strokePath()
    }
    box(CGRect(x: 200, y: 412, width: 230, height: 200), 56, 0xffffff)
    box(CGRect(x: 594, y: 600, width: 230, height: 180), 52, 0x1769e0)
    box(CGRect(x: 594, y: 244, width: 230, height: 180), 52, 0xffd23e)
    return NSBitmapImageRep(cgImage: c.makeImage()!).representation(using: .png, properties: [:])!
}

for s in [16, 32, 128, 256, 512] {
    try draw(s).write(to: URL(fileURLWithPath: "\(out)/icon_\(s)x\(s).png"))
    try draw(s * 2).write(to: URL(fileURLWithPath: "\(out)/icon_\(s)x\(s)@2x.png"))
}
