"""Package the project2-only bridge and install it without altering the old extension."""
import json
import zipfile
from environment import ROOT, vscode

def main():
    source = ROOT / "integrations/wokwi-preview"
    manifest = json.loads((source / "package.json").read_text("utf-8"))
    output = ROOT / ".local/hardware-claw2-wokwi-preview.vsix"
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in ("package.json", "extension.js"):
            bundle.write(source / name, "extension/" + name)
        bundle.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="json" ContentType="application/json"/><Default Extension="js" ContentType="application/javascript"/><Default Extension="vsixmanifest" ContentType="text/xml"/></Types>')
        bundle.writestr("extension.vsixmanifest", f'<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011"><Metadata><Identity Language="en-US" Id="wokwi-preview" Version="{manifest["version"]}" Publisher="hardware-claw2"/><DisplayName>Hardware-CLAW 2 Wokwi Preview</DisplayName><Description xml:space="preserve">Project2 Wokwi bridge</Description></Metadata><Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets></PackageManifest>')
    result = vscode(["--install-extension", str(output), "--force"])
    print(json.dumps({"installed": result.returncode == 0, "extension": "hardware-claw2.wokwi-preview", "output": result.stdout}, ensure_ascii=False))
    return result.returncode

if __name__ == "__main__":
    raise SystemExit(main())
