import SwiftUI
import AppKit
import UniformTypeIdentifiers

// SwiftUI localizes literals, but constructed labels and AppKit dialogs need
// the same bundle lookup explicitly. Never look up a layer name or file path.
private func localized(_ key: String, _ count: Int? = nil) -> String {
    let text = Bundle.main.localizedString(forKey: key, value: nil, table: nil)
    guard let count = count else { return text }
    return text.replacingOccurrences(of: "{0}", with: String(count))
}

private func localizedError(_ error: String) -> String {
    let suffix = "Save a copy to keep this edit."
    if error.hasSuffix(" " + suffix) {
        return localized(String(error.dropLast(suffix.count + 1))) + " " + localized(suffix)
    }
    return localized(error)
}

private struct Layer: Decodable, Identifiable {
    let id, name: String
    let locked, visible, group: Bool
    let count: Int
    let adjustment: String?
    var drawable: Bool { visible && !locked && !group && adjustment == nil }
}

private struct Document: Decodable {
    let size: [Int]
    let revision, active: String
    let history: Int
    let undo, redo: Bool
    let layers: [Layer]
}

private struct Answer: Decodable {
    let document: Document?
    let path, error, exported: String?
    let image: Data?
    let unsaved: Bool?
    let warnings: [String]?
    let ticket: String?
    let review: FileReview?
}

private struct FileReview: Decodable {
    struct ErrorSample: Decodable { let mean_de76: Double }
    let before, candidate: ErrorSample?
    let counts: [String: Int]?
    let removed, replaced: [String]?
    let warnings: [String]?
}

// Lazily launch one local engine per window. All I/O stays off the main actor.
private final class Engine {
    private var task: Process?
    private let input = Pipe(), output = Pipe()
    private let queue = DispatchQueue(label: "studio.engine")
    func request(_ packet: [String: Any], then: @escaping (Result<Answer, Error>) -> Void) {
        queue.async {
            do {
                if self.task == nil {
                    let process = Process()
                    process.executableURL = Bundle.main.resourceURL!.appendingPathComponent("bin/photomind")
                    process.arguments = ["--studio-stdio"]
                    process.standardInput = self.input
                    process.standardOutput = self.output
                    try process.run()
                    self.task = process
                }
                guard self.task?.isRunning == true else { throw CocoaError(.fileReadUnknown) }
                var data = try JSONSerialization.data(withJSONObject: packet)
                data.append(10)
                try self.input.fileHandleForWriting.write(contentsOf: data)
                var result = Data()
                while result.last != 10 {
                    let part = self.output.fileHandleForReading.availableData
                    if part.isEmpty { throw CocoaError(.fileReadCorruptFile) }
                    result.append(part)
                }
                let reply = try JSONDecoder().decode(Answer.self, from: result)
                DispatchQueue.main.async { then(.success(reply)) }
            } catch {
                DispatchQueue.main.async { then(.failure(error)) }
            }
        }
    }
}

private final class Studio: ObservableObject {
    @Published var doc: Document?
    @Published var picture: NSImage?
    @Published var file: URL?
    @Published var error: String?
    @Published var busy = false
    @Published var pending = false
    @Published var target = ""
    @Published var creating = false
    @Published var color: Color = .black
    @Published var size = 18.0
    @Published var brush = "oil"
    private let engine = Engine()
    var ready: Bool { doc != nil && !busy && !pending }
    var canPaint: Bool { ready && doc?.layers.first(where: { $0.id == target })?.drawable == true }
    var smoke: Bool { CommandLine.arguments.contains("--smoke-test") }

    func request(_ cmd: String, _ args: [String: Any] = [:]) {
        guard !busy else { NSSound.beep(); return }
        var packet = args
        packet["cmd"] = cmd
        packet["base"] = doc?.revision
        busy = true
        engine.request(packet) { [self] result in
            defer { busy = false }
            switch result {
            case .failure(let problem):
                error = problem.localizedDescription
            case .success(let reply):
                error = reply.error.map(localizedError)
                pending = reply.unsaved ?? pending
                if let notes = reply.warnings, !notes.isEmpty {
                    error = notes.map { localized($0) }.joined(separator: "\n")
                }
                if let report = reply.review, let ticket = reply.ticket, let image = reply.image {
                    let apply = review(report, image)
                    // Wait until the current reply has released the busy flag.
                    DispatchQueue.main.async { [self] in
                        request(apply ? "receive" : "discardReview", ["ticket":ticket])
                    }
                }
                if let document = reply.document, let path = reply.path,
                   let bytes = reply.image, let image = NSImage(data: bytes) {
                    let url = URL(fileURLWithPath: path)
                    if file != url || cmd == "layer" || !document.layers.contains(where: { $0.id == target }) {
                        target = document.active
                    }
                    file = url
                    doc = document
                    picture = image
                    NSDocumentController.shared.noteNewRecentDocumentURL(url)
                }
                if let path = reply.exported, !smoke {
                    NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
                }
            }
            if smoke {
                if error != nil || picture == nil { print(error ?? "No rendered preview"); exit(1) }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                    guard let window = NSApp.windows.first(where: { $0.isVisible }) else { exit(2) }
                    window.displayIfNeeded()
                    print("PhotoMind window OK", localized("Open Project…"))
                    exit(0)
                }
            }
        }
    }

    func open(_ url: URL) {
        if pending { error = localized("Save a copy of the current edit first."); return }
        if ["psd","ora"].contains(url.pathExtension.lowercased()) {
            let save = NSSavePanel()
            save.title = localized("Save a Copy…")
            save.nameFieldStringValue = url.deletingPathExtension().lastPathComponent + ".photomind"
            if let type = UTType(filenameExtension:"photomind") { save.allowedContentTypes = [type] }
            if save.runModal() == .OK, let dest = save.url {
                request("import", ["source":url.path, "path":dest.path])
            }
            return
        }
        request("open", ["path":url.path])
    }

    enum FileAction { case open, receive, match }
    func choose(_ action: FileAction = .open) {
        let panel = NSOpenPanel()
        let extensions: [String]
        switch action {
        case .open: extensions = ["photomind","impasto","psd","ora"]
        case .receive: extensions = ["psd","ora"]
        case .match:
            panel.title = localized("Match colors")
            extensions = ["png","jpg","jpeg","tif","tiff","bmp","webp"]
        }
        panel.allowedContentTypes = extensions.compactMap { UTType(filenameExtension:$0) }
        if panel.runModal() == .OK, let url = panel.url {
            if action == .open { open(url) }
            else { request("review", ["path":url.path, "reference":action == .match]) }
        }
    }

    private func review(_ report: FileReview, _ bytes: Data) -> Bool {
        guard let image = NSImage(data:bytes) else { return false }
        let preview = NSImageView(frame: NSRect(x:0, y:0, width:440, height:260))
        preview.image = image
        preview.imageScaling = .scaleProportionallyUpOrDown
        let alert = NSAlert()
        alert.accessoryView = preview
        alert.messageText = localized(report.before == nil ? "Review returned layers" : "Match colors")
        let labels = [("patched","Retouched"), ("added","Added"), ("metadata","Properties changed"),
                      ("replaced","Replaced"), ("removed","Removed")]
        var details: [String] = []
        if let before = report.before, let after = report.candidate {
            details.append(localized("Mean color error") + String(format:" · ΔE76  %.2f → %.2f", before.mean_de76, after.mean_de76))
            details.append(localized("Only editable native paint changes. Imported layers stay intact."))
        }
        let counts = report.counts ?? [:]
        for (key, label) in labels where (counts[key] ?? 0) > 0 {
            let names = key == "removed" ? report.removed : (key == "replaced" ? report.replaced : nil)
            let list = names.map { "   " + $0.joined(separator:" · ") } ?? ""
            details.append(localized(label) + " · " + String(counts[key] ?? 0) + list)
        }
        details.append(contentsOf:(report.warnings ?? []).map { localized($0) })
        details.append(localized("Apply as one undoable revision."))
        alert.informativeText = details.joined(separator:"\n")
        alert.addButton(withTitle: localized("Apply changes"))
        alert.addButton(withTitle: localized("Cancel"))
        return alert.runModal() == .alertFirstButtonReturn
    }

    func destination(_ ext: String, create: [Int]? = nil) {
        let panel = NSSavePanel()
        let name = create == nil ? (file?.deletingPathExtension().lastPathComponent ?? localized("Canvas")) : localized("Untitled")
        let suffix = ext == "photomind" && create == nil ? " " + localized("copy") : ""
        panel.nameFieldStringValue = name + suffix + "." + ext
        if let type = UTType(filenameExtension: ext) { panel.allowedContentTypes = [type] }
        if panel.runModal() == .OK, let url = panel.url {
            if let dims = create {
                request("new", ["path":url.path, "width":dims[0], "height":dims[1]])
            } else {
                // NSSavePanel has already asked the user before replacing an export.
                request(ext == "photomind" ? "copy" : "export",
                        ["path":url.path, "replace":FileManager.default.fileExists(atPath:url.path)])
            }
        }
    }

    func stroke(_ points: [CGPoint], box: CGSize) {
        guard let d = doc, !points.isEmpty, canPaint else { return }
        let rgb = NSColor(color).usingColorSpace(.sRGB) ?? .black
        let hex = String(format: "#%02X%02X%02X", Int(rgb.redComponent*255),
                         Int(rgb.greenComponent*255), Int(rgb.blueComponent*255))
        let xy = points.map { [$0.x * Double(d.size[0]) / box.width, $0.y * Double(d.size[1]) / box.height] }
        request("stroke", ["points":xy, "brush":brush, "size":size, "color":hex, "layer":target])
    }
}

private struct Surface: View {
    @ObservedObject var studio: Studio
    @State private var points = [CGPoint]()
    var body: some View {
        ZStack {
            Color(nsColor: .underPageBackgroundColor)
            if let view = studio.picture, let doc = studio.doc {
                Image(nsImage: view).resizable()
                    .aspectRatio(CGFloat(doc.size[0])/CGFloat(doc.size[1]), contentMode:.fit)
                    .background(.white)
                    .overlay {
                        GeometryReader { geo in
                            Path { path in path.addLines(points) }
                                .stroke(studio.brush == "eraser" ? Color.white : studio.color,
                                        style: StrokeStyle(lineWidth: studio.size * geo.size.width /
                                                           Double(doc.size[0]), lineCap:.round, lineJoin:.round))
                                .contentShape(Rectangle())
                                .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                                    if studio.canPaint { points.append(value.location) }
                                }.onEnded { _ in
                                    studio.stroke(points, box: geo.size)
                                    points = []
                                })
                        }.clipped()
                    }.padding(32)
            } else {
                VStack(spacing: 22) {
                    Text("PhotoMind").font(.system(size: 38, weight:.bold)).italic()
                    HStack {
                        Button("Open Project…") { studio.choose() }.keyboardShortcut("o")
                        Button("New Canvas…") { studio.creating = true }.buttonStyle(.borderedProminent)
                    }
                    if !NSDocumentController.shared.recentDocumentURLs.isEmpty {
                        Divider().frame(width:320)
                        ForEach(NSDocumentController.shared.recentDocumentURLs.prefix(5), id:\.self) { url in
                            Button(url.deletingPathExtension().lastPathComponent) { studio.open(url) }
                                .buttonStyle(.link).lineLimit(1).help(url.path)
                        }
                    }
                }.disabled(studio.busy)
            }
            if studio.busy { ProgressView().controlSize(.small).padding(12).background(.regularMaterial, in: Capsule()) }
        }
    }
}

private struct Workspace: View {
    @ObservedObject var studio: Studio
    @State private var width = 1800
    @State private var height = 1200
    var body: some View {
        HStack(spacing:0) {
            Surface(studio: studio)
            if let doc = studio.doc {
                Divider()
                VStack(alignment: .leading, spacing: 12) {
                    Text("Brush").font(.headline)
                    Picker("Preset", selection: $studio.brush) {
                        ForEach(["round","soft","filbert","oil","loaded_oil","dry","gouache","pencil","eraser"], id:\.self) {
                            Text(localized($0.replacingOccurrences(of:"_", with:" ").capitalized)).tag($0)
                        }
                    }.labelsHidden()
                    HStack {
                        ColorPicker("Color", selection:$studio.color, supportsOpacity:false).labelsHidden()
                        Slider(value:$studio.size, in:1...180, step:1)
                        Text("\(Int(studio.size)) px").monospacedDigit()
                    }
                    Divider()
                    HStack {
                        Text("Layers").font(.headline)
                        Spacer()
                        Button { studio.request("layer",["name":localized("Layer {0}", doc.layers.count + 1)]) }
                            label: { Image(systemName:"plus") }.disabled(!studio.ready)
                            .help("New layer")
                    }
                    ScrollView {
                        LazyVStack(spacing: 3) {
                            ForEach(doc.layers.reversed()) { layer in
                                HStack {
                                    Button { studio.request("visibility",["layer":layer.id,"visible":!layer.visible]) }
                                        label: { Image(systemName:layer.visible ? "eye" : "eye.slash").frame(width:20) }
                                        .buttonStyle(.borderless).disabled(!studio.ready)
                                        .help(localized(layer.visible ? "Hide layer" : "Show layer"))
                                    Text(layer.name).lineLimit(1)
                                    Spacer()
                                    if layer.locked { Image(systemName:"lock") }
                                    else if layer.group { Image(systemName:"folder") }
                                    else { Text(String(layer.count)).foregroundStyle(.secondary) }
                                }.padding(7)
                                .background(studio.target == layer.id ? Color.accentColor.opacity(0.18) : .clear,
                                            in: RoundedRectangle(cornerRadius:5))
                                .contentShape(Rectangle()).onTapGesture { studio.target = layer.id }
                            }
                        }
                    }
                    Divider()
                    let revisions = localized(doc.history == 1 ? "{0} revision" : "{0} revisions", doc.history)
                    Text(verbatim: "\(doc.size[0]) × \(doc.size[1]) px  ·  \(revisions)")
                    Text(localized(studio.pending ? "Unsaved · Save a copy" : "Edits save automatically"))
                        .font(.caption).foregroundColor(studio.pending ? .orange : .secondary)
                    if let url = studio.file {
                        Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([url]) }
                            .buttonStyle(.link).help(url.path)
                    }
                }.padding(16).frame(width:255)
            }
        }.frame(minWidth: 820, minHeight: 540)
        .navigationTitle(studio.file?.lastPathComponent ?? "PhotoMind")
        .onOpenURL { studio.open($0) }
        .onAppear {
            if studio.smoke, let path = CommandLine.arguments.last { studio.open(URL(fileURLWithPath:path)) }
        }
        .toolbar {
            Button { studio.creating = true } label: { Label("New",systemImage:"plus") }
                .keyboardShortcut("n").disabled(studio.busy || studio.pending)
            Button { studio.choose() } label: { Label("Open",systemImage:"folder") }
                .keyboardShortcut("o").disabled(studio.busy || studio.pending)
            if let doc = studio.doc {
                Button { studio.request("undo") } label: { Label("Undo",systemImage:"arrow.uturn.backward") }
                    .keyboardShortcut("z").disabled(!studio.ready || !doc.undo)
                Button { studio.request("redo") } label: { Label("Redo",systemImage:"arrow.uturn.forward") }
                    .keyboardShortcut("z",modifiers:[.command,.shift]).disabled(!studio.ready || !doc.redo)
                Button { if let file = studio.file { studio.open(file) } }
                    label: { Label("Reload from Disk",systemImage:"arrow.clockwise") }.disabled(!studio.ready)
                Button("Save a Copy…") { studio.destination("photomind") }
                    .keyboardShortcut("s",modifiers:[.command,.shift]).disabled(studio.busy)
                Button("Receive changes…") { studio.choose(.receive) }.disabled(!studio.ready)
                Button("Match colors to a reference…") { studio.choose(.match) }.disabled(!studio.ready)
                Menu("Export") {
                    ForEach(["png","psd","ora","jpg"],id:\.self) { ext in
                        Button(ext.uppercased() + "…") { studio.destination(ext) }
                    }
                }.disabled(studio.busy)
            }
        }
        .sheet(isPresented: $studio.creating) {
            Form {
                Text("New Canvas").font(.headline)
                TextField("Width (px)",value:$width,format:.number.grouping(.never))
                TextField("Height (px)",value:$height,format:.number.grouping(.never))
                HStack {
                    Button("Cancel") { studio.creating = false }.keyboardShortcut(.cancelAction)
                    Button("Create…") {
                        studio.creating = false
                        DispatchQueue.main.async { studio.destination("photomind", create:[width,height]) }
                    }.keyboardShortcut(.defaultAction).disabled(width < 1 || height < 1)
                }
            }.frame(width:280).padding(24)
        }
        .alert("PhotoMind", isPresented: Binding(get:{ studio.error != nil },set:{ if !$0 { studio.error=nil } })) {
            Button("OK") { studio.error = nil }
        } message: { Text(studio.error ?? "") }
    }
}

private class Delegate: NSObject, NSApplicationDelegate {
    let studio = Studio()
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if studio.busy { NSSound.beep(); return .terminateCancel }
        if studio.pending {
            let alert = NSAlert()
            alert.messageText = localized("Discard the edit that could not be saved?")
            alert.addButton(withTitle:localized("Cancel"))
            alert.addButton(withTitle:localized("Discard"))
            return alert.runModal() == .alertSecondButtonReturn ? .terminateNow : .terminateCancel
        }
        return .terminateNow
    }
}

@main struct PhotoMind: App {
    @NSApplicationDelegateAdaptor(Delegate.self) private var delegate
    var body: some Scene {
        Window("PhotoMind", id:"main") { Workspace(studio: delegate.studio) }
            .defaultSize(width:1120, height:740)
    }
}
