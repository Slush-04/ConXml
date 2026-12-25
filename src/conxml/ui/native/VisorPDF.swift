import AppKit
import PDFKit

final class Visor: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let url: URL
    let documento: PDFDocument
    let pdf = PDFView()
    var ventana: NSWindow!
    let indice = NSTextField(labelWithString: "")
    enum Ajuste { case pagina, ancho, manual }
    var modo: Ajuste = .pagina
    let porcentaje = NSTextField(labelWithString: "")
    lazy var atras = boton("Anterior", #selector(anterior))
    lazy var adelante = boton("Siguiente", #selector(siguiente))

    init(url: URL, documento: PDFDocument) {
        self.url = url
        self.documento = documento
    }

    func boton(_ texto: String, _ accion: Selector) -> NSButton {
        let b = NSButton(title: texto, target: self, action: accion)
        b.bezelStyle = .rounded
        return b
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        ventana = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 800),
            styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        ventana.title = "ConXml — Vista previa PDF"
        ventana.minSize = NSSize(width: 700, height: 480)
        ventana.isReleasedWhenClosed = false
        ventana.delegate = self
        let contenido = ventana.contentView!
        let espacio = NSView()
        espacio.setContentHuggingPriority(.defaultLow, for: .horizontal)
        porcentaje.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        porcentaje.alignment = .center
        porcentaje.widthAnchor.constraint(equalToConstant: 46).isActive = true
        let barra = NSStackView(views: [atras, indice,
            adelante, boton("−", #selector(reducir)), porcentaje,
            boton("+", #selector(ampliar)), boton("Ajustar página", #selector(ajustar)),
            boton("Ajustar ancho", #selector(ajustarAncho)), espacio,
            boton("Guardar PDF…", #selector(guardar))])
        barra.orientation = .horizontal
        barra.spacing = 8
        barra.translatesAutoresizingMaskIntoConstraints = false
        pdf.translatesAutoresizingMaskIntoConstraints = false
        contenido.addSubview(barra)
        contenido.addSubview(pdf)
        NSLayoutConstraint.activate([
            barra.topAnchor.constraint(equalTo: contenido.topAnchor, constant: 12),
            barra.leadingAnchor.constraint(equalTo: contenido.leadingAnchor, constant: 12),
            barra.trailingAnchor.constraint(equalTo: contenido.trailingAnchor, constant: -12),
            pdf.topAnchor.constraint(equalTo: barra.bottomAnchor, constant: 12),
            pdf.leadingAnchor.constraint(equalTo: contenido.leadingAnchor),
            pdf.trailingAnchor.constraint(equalTo: contenido.trailingAnchor),
            pdf.bottomAnchor.constraint(equalTo: contenido.bottomAnchor)])
        pdf.document = documento
        pdf.displayMode = .singlePage
        pdf.displayDirection = .vertical
        pdf.autoScales = true
        pdf.minScaleFactor = 0.05
        pdf.maxScaleFactor = 8
        NotificationCenter.default.addObserver(self, selector: #selector(actualizar), name: .PDFViewPageChanged, object: pdf)
        NotificationCenter.default.addObserver(self, selector: #selector(actualizarEscala), name: .PDFViewScaleChanged, object: pdf)
        actualizar()
        ventana.center()
        ventana.makeKeyAndOrderFront(nil)
        contenido.layoutSubtreeIfNeeded()
        ajustar()
        // PDFKit termina de resolver su área visible después de mostrar la ventana.
        DispatchQueue.main.async { self.ajustar() }
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func actualizar() {
        let pagina = pdf.currentPage.map { documento.index(for: $0) + 1 } ?? 1
        indice.stringValue = "Página \(pagina) de \(documento.pageCount)"
        atras.isEnabled = pagina > 1
        adelante.isEnabled = pagina < documento.pageCount
        aplicarAjuste()
    }
    @objc func actualizarEscala() {
        porcentaje.stringValue = "\(Int((pdf.scaleFactor * 100).rounded()))%"
    }
    @objc func anterior() { pdf.goToPreviousPage(nil) }
    @objc func siguiente() { pdf.goToNextPage(nil) }
    @objc func ampliar() { modo = .manual; pdf.autoScales = false; pdf.zoomIn(nil) }
    @objc func reducir() { modo = .manual; pdf.autoScales = false; pdf.zoomOut(nil) }
    @objc func ajustar() { modo = .pagina; aplicarAjuste() }
    @objc func ajustarAncho() { modo = .ancho; aplicarAjuste() }

    func aplicarAjuste() {
        guard modo != .manual, let pagina = pdf.currentPage else { return }
        pdf.autoScales = modo == .pagina
        let ancho = pagina.bounds(for: pdf.displayBox).width
        let escala = modo == .pagina ? pdf.scaleFactorForSizeToFit : (pdf.bounds.width - 32) / max(1, ancho)
        if escala > 0 { pdf.scaleFactor = min(pdf.maxScaleFactor, max(pdf.minScaleFactor, escala)) }
        actualizarEscala()
    }
    func windowDidResize(_ notification: Notification) {
        aplicarAjuste()
    }
    @objc func guardar() {
        let panel = NSSavePanel()
        panel.title = "Guardar PDF"
        panel.allowedFileTypes = ["pdf"]
        panel.nameFieldStringValue = url.lastPathComponent
        panel.beginSheetModal(for: ventana) { respuesta in
            guard respuesta == .OK, let destino = panel.url else { return }
            do { try Data(contentsOf: self.url).write(to: destino, options: .atomic) }
            catch {
                let alerta = NSAlert(error: error)
                alerta.beginSheetModal(for: self.ventana)
            }
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

guard CommandLine.arguments.count == 2 else { exit(2) }
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let documento = PDFDocument(url: url), documento.pageCount > 0 else { exit(3) }
let delegado = Visor(url: url, documento: documento)
let app = NSApplication.shared
app.setActivationPolicy(.regular)
app.delegate = delegado
app.run()
