// Titel- und Schlusskarte für den Trailer (1920 × 1080, schwarz, Systemschrift; nur macOS, vm/trailer.sh).
// Aufruf: swift vm/trailer-karten.swift <Ordner>  → <Ordner>/titel.png und ende.png
import AppKit

func karte(_ datei: String, _ zeilen: [(String, CGFloat, NSFont.Weight, NSColor)], abstand: CGFloat) {
    let b = 1920, h = 1080
    guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: b, pixelsHigh: h, bitsPerSample: 8,
                                     samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                                     bytesPerRow: 0, bitsPerPixel: 0) else { fatalError("Bild") }
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSColor.black.setFill()
    NSRect(x: 0, y: 0, width: b, height: h).fill()
    let texte = zeilen.map { (text, groesse, gewicht, farbe) -> NSAttributedString in
        let absatz = NSMutableParagraphStyle()
        absatz.alignment = .center
        return NSAttributedString(string: text, attributes: [
            .font: NSFont.systemFont(ofSize: groesse, weight: gewicht),
            .foregroundColor: farbe,
            .paragraphStyle: absatz,
            .kern: groesse > 60 ? -1.5 : 0.0,
        ])
    }
    let hoehen = texte.map { $0.size().height }
    let gesamt = hoehen.reduce(0, +) + abstand * CGFloat(texte.count - 1)
    var y = (CGFloat(h) + gesamt) / 2
    for (t, hh) in zip(texte, hoehen) {
        y -= hh
        t.draw(in: NSRect(x: 0, y: y, width: CGFloat(b), height: hh))
        y -= abstand
    }
    NSGraphicsContext.restoreGraphicsState()
    guard let png = rep.representation(using: .png, properties: [:]) else { fatalError("PNG") }
    try! png.write(to: URL(fileURLWithPath: datei))
}

let ordner = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "."
let grau = NSColor(calibratedWhite: 0.62, alpha: 1)
karte(ordner + "/titel.png", [
    ("One Humanity OS", 104, .semibold, .white),
    ("Jede App eine Kachel. Nie Überlappungen.", 40, .regular, grau),
], abstand: 22)
karte(ordner + "/ende.png", [
    ("One Humanity OS", 104, .semibold, .white),
    ("Ungeschnittene Echtzeit-Aufnahme · Debian 13", 34, .regular, grau),
], abstand: 26)
print("ok")
