import AppKit

let a = CommandLine.arguments
guard a.count == 3, let image = NSImage(contentsOfFile: a[1]) else { exit(2) }
exit(NSWorkspace.shared.setIcon(image, forFile: a[2], options: []) ? 0 : 1)
