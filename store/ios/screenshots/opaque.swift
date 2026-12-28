import Foundation
import CoreGraphics
import ImageIO

// Create a new RGB image at the native resolution, without an alpha channel.
for path in CommandLine.arguments.dropFirst() {
    try autoreleasepool {
        let url = URL(fileURLWithPath: path)
        let data = try Data(contentsOf: url)
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil),
              let space = CGColorSpace(name: CGColorSpace.sRGB),
              let canvas = CGContext(data: nil, width: image.width, height: image.height,
                                     bitsPerComponent: 8, bytesPerRow: 0, space: space,
                                     bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
        else { fatalError("Cannot decode \(path)") }
        let bounds = CGRect(x: 0, y: 0, width: image.width, height: image.height)
        canvas.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
        canvas.fill(bounds)
        canvas.draw(image, in: bounds)
        let bytes = NSMutableData()
        guard let rgb = canvas.makeImage(),
              let destination = CGImageDestinationCreateWithData(bytes, "public.png" as CFString, 1, nil)
        else { fatalError("Cannot create RGB output") }
        CGImageDestinationAddImage(destination, rgb, nil)
        guard CGImageDestinationFinalize(destination) else { fatalError("Cannot encode \(path)") }
        try (bytes as Data).write(to: url, options: .atomic)
    }
}
