import AppKit

// Keep the secret in AppKit. Neither the web view nor the parent process sees it.
@MainActor final class KeyEntry:NSView {
    private let secure=NSSecureTextField()
    private let visible=NSTextField()
    private let toggle=NSButton(checkboxWithTitle:"Hiện khóa trên máy này",target:nil,action:nil)
    private var input:NSTextField {visible.isHidden ? secure : visible}
    @objc private func reveal(){
        let old=input
        let new:NSTextField=toggle.state == .on ? visible : secure
        guard old !== new else{return}
        window?.makeFirstResponder(nil)
        new.stringValue=old.stringValue
        old.stringValue=""
        old.isHidden=true
        new.isHidden=false
        window?.makeFirstResponder(new)
        (new.currentEditor() as? NSTextView)?.setSelectedRange(NSRange(location:new.stringValue.utf16.count,length:0))
    }
    func ask(_ panel:NSAlert,placeholder:String)->String? {
        let menu=NSMenu()
        let root=NSMenuItem()
        menu.addItem(root)
        let editing=NSMenu(title:"Sửa")
        editing.addItem(withTitle:"Dán",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        editing.addItem(withTitle:"Chọn tất cả",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        root.submenu=editing
        NSApp.mainMenu=menu
        for field in [secure,visible] {
            field.frame=NSRect(x:0,y:32,width:380,height:28)
            field.placeholderString=placeholder
            field.font = .monospacedSystemFont(ofSize:12,weight:.regular)
            field.isAutomaticTextCompletionEnabled=false
            field.usesSingleLineMode=true
            addSubview(field)
        }
        visible.isHidden=true
        toggle.target=self
        toggle.action=#selector(reveal)
        toggle.frame=NSRect(x:0,y:0,width:370,height:26)
        addSubview(toggle)
        panel.accessoryView=self
        panel.addButton(withTitle:"Hủy")
        panel.addButton(withTitle:"Đồng ý gửi một lần")
        panel.window.initialFirstResponder=secure
        panel.window.sharingType = .none
        defer{secure.stringValue="";visible.stringValue=""}
        guard panel.runModal() == .alertSecondButtonReturn else{return nil}
        return input.stringValue
    }
}
