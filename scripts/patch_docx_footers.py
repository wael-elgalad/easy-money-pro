"""Post-process the review report docx for WPS compatibility (per toc.md):
1. Footer instrText: bare PAGE -> PAGE \\* ROMAN / PAGE \\* arabic (by marker).
2. Strip the invisible RMK/AMK markers.
3. Remove empty <w:pgNumType/> elements from document.xml.
"""
import re
import shutil
import sys
import zipfile

path = sys.argv[1]
tmp = path + ".tmp"

with zipfile.ZipFile(path, "r") as zin:
    names = zin.namelist()
    data = {n: zin.read(n) for n in names}

instr_re = re.compile(rb"(<w:instrText[^>]*>)\s*PAGE\s*(</w:instrText>)")

for name in list(data.keys()):
    if name.startswith("word/footer") and name.endswith(".xml"):
        xml = data[name]
        if b"RMK" in xml:
            fmt = b" PAGE \\* ROMAN \\* MERGEFORMAT "
        elif b"AMK" in xml:
            fmt = b" PAGE \\* arabic \\* MERGEFORMAT "
        else:
            continue
        xml = instr_re.sub(lambda m: m.group(1) + fmt + m.group(2), xml)
        xml = xml.replace(b"RMK", b"").replace(b"AMK", b"")
        data[name] = xml
        print(f"patched {name}")

docxml = data["word/document.xml"]
n1 = docxml.count(b"<w:pgNumType/>")
docxml = docxml.replace(b"<w:pgNumType/>", b"")
print(f"removed {n1} empty pgNumType")

# Remove docx-js cached sample TOC entry (hyperlink right after the field
# "separate" run inside the TOC paragraph) — it duplicates the first heading.
before = len(docxml)
docxml, n2 = re.subn(
    rb'(<w:r><w:fldChar w:fldCharType="separate"/></w:r>)<w:hyperlink[^>]*>.*?</w:hyperlink>',
    rb"\1",
    docxml,
    flags=re.DOTALL,
)
print(f"removed {n2} cached sample TOC entries")
data["word/document.xml"] = docxml

with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for n in names:
        zout.writestr(n, data[n])
shutil.move(tmp, path)
print("OK", path)
