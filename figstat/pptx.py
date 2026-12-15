"""A small PowerPoint (.pptx) writer: one graph picture per slide, with its name as the title. Standard library only."""
from __future__ import annotations
import io
import zipfile
from xml.sax.saxutils import escape

from PIL import Image

W, H = 9144000, 6858000            # 10 x 7.5 inches in EMU
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _rels(items):
    body = "".join(f'<Relationship Id="{i}" Type="{REL}/{t}" Target="{target}"/>' for i, t, target in items)
    return HEAD + f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def _solid(c):
    return f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill>'


THEME = HEAD + ('<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="FigStat"><a:themeElements>'
                '<a:clrScheme name="FigStat"><a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
                '<a:dk2><a:srgbClr val="1F2A44"/></a:dk2><a:lt2><a:srgbClr val="EEF1F6"/></a:lt2>'
                + "".join(f'<a:accent{i}><a:srgbClr val="{c}"/></a:accent{i}>' for i, c in
                          enumerate(["3A5F9F", "9B3A45", "4D8F7A", "D19A3F", "7B6AA8", "8A6F5A"], 1))
                + '<a:hlink><a:srgbClr val="3A5F9F"/></a:hlink><a:folHlink><a:srgbClr val="7B6AA8"/></a:folHlink></a:clrScheme>'
                '<a:fontScheme name="FigStat"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
                '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
                '<a:fmtScheme name="FigStat"><a:fillStyleLst>' + _solid("FFFFFF") * 3 + '</a:fillStyleLst>'
                '<a:lnStyleLst>' + "".join(f'<a:ln w="{w}">' + _solid("000000") + '</a:ln>' for w in (9525, 12700, 19050)) + '</a:lnStyleLst>'
                '<a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3 + '</a:effectStyleLst>'
                '<a:bgFillStyleLst>' + _solid("FFFFFF") * 3 + '</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')

TREE = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
MASTER = HEAD + (f'<p:sldMaster {NS}><p:cSld><p:spTree>{TREE}</p:spTree></p:cSld>'
                 '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
                 'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                 '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
LAYOUT = HEAD + f'<p:sldLayout {NS} type="blank" preserve="1"><p:cSld name="Blank"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'


def _slide(title, cx, cy, x, y):
    text = escape(title)
    return HEAD + (f'<p:sld {NS}><p:cSld><p:spTree>{TREE}'
                   '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                   f'<p:spPr><a:xfrm><a:off x="457200" y="228600"/><a:ext cx="{W - 914400}" cy="640080"/></a:xfrm>'
                   '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                   f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-GB" sz="2400" b="1"/><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>'
                   f'<p:pic><p:nvPicPr><p:cNvPr id="3" name="{text}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                   '<p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                   f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
                   '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def slides(pictures):
    """pictures: list of (title, PNG bytes). Returns the .pptx file as bytes."""
    if not pictures:
        raise ValueError("choose at least one graph")
    buf = io.BytesIO()
    n = len(pictures)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        overrides = "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                            for i in range(1, n + 1))
        z.writestr("[Content_Types].xml", HEAD + (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
            f'{overrides}</Types>'))
        z.writestr("_rels/.rels", _rels([("rId1", "officeDocument", "ppt/presentation.xml")]))
        ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(n))
        z.writestr("ppt/presentation.xml", HEAD + (
            f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="{H}" cy="{W}"/></p:presentation>'))
        z.writestr("ppt/_rels/presentation.xml.rels", _rels(
            [("rId1", "slideMaster", "slideMasters/slideMaster1.xml")]
            + [(f"rId{i + 2}", "slide", f"slides/slide{i + 1}.xml") for i in range(n)]
            + [(f"rId{n + 2}", "theme", "theme/theme1.xml")]))
        z.writestr("ppt/slideMasters/slideMaster1.xml", MASTER)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels(
            [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", LAYOUT)
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/theme/theme1.xml", THEME)
        top, margin = 960120, 457200
        for i, (title, png) in enumerate(pictures, 1):
            w, h = Image.open(io.BytesIO(png)).size
            box_w, box_h = W - 2 * margin, H - top - margin
            scale = min(box_w / w, box_h / h)
            cx, cy = int(w * scale), int(h * scale)
            z.writestr(f"ppt/slides/slide{i}.xml", _slide(title, cx, cy, (W - cx) // 2, top + (box_h - cy) // 2))
            z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", _rels(
                [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "image", f"../media/image{i}.png")]))
            z.writestr(f"ppt/media/image{i}.png", png)
    return buf.getvalue()


MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
