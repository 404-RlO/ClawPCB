"""Package the local panel with a machine-only project locator and install it."""
import json
import zipfile
from xml.sax.saxutils import escape
from environment import ROOT, vscode


def main():
    source = ROOT / "integrations/agent-panel"
    manifest = json.loads((source / "package.json").read_text("utf-8"))
    output = ROOT / ".local/hardware-claw2-agent-panel.vsix"
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        for file in source.rglob("*"):
            if file.is_file():
                bundle.write(file, "extension/" + file.relative_to(source).as_posix())
        bundle.writestr("extension/local-root.json", json.dumps({"root": str(ROOT)}))
        bundle.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="json" ContentType="application/json"/><Default Extension="js" ContentType="application/javascript"/><Default Extension="css" ContentType="text/css"/><Default Extension="html" ContentType="text/html"/><Default Extension="vsixmanifest" ContentType="text/xml"/></Types>')
        bundle.writestr("extension.vsixmanifest", f'<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"><Metadata><Identity Language="en-US" Id="agent-panel" Version="{escape(manifest["version"])}" Publisher="hardware-claw2"/><DisplayName>Hardware-CLAW 2 Agent</DisplayName><Description xml:space="preserve">Local LangChain DeepSeek Agent</Description></Metadata><Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets></PackageManifest>')
    result = vscode(["--install-extension", str(output), "--force"])
    print(json.dumps({"installed": result.returncode == 0, "extension": "hardware-claw2.agent-panel", "output": result.stdout}, ensure_ascii=False))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
