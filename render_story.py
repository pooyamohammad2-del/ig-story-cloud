import json
import os
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FONTS_DIR = BASE_DIR / "fonts"

BROWSER_CANDIDATES = [
    # Linux (GitHub Actions ubuntu-latest)
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    # Windows
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

THEMES = {
    "darycheh": {
        "brand_name": "دَریچه",
        "tagline": "کالبدشکافی ذهن و مغز",
        "handle": "@darycheh_",
        "bg": "radial-gradient(circle at 20% 18%, rgba(56,189,248,0.22), transparent 45%), radial-gradient(circle at 82% 76%, rgba(99,102,241,0.20), transparent 48%), linear-gradient(165deg, #050914 0%, #0B1528 52%, #060D1D 100%)",
        "scrim": "linear-gradient(180deg, rgba(4,8,20,0.68) 0%, rgba(4,8,20,0.06) 24%, rgba(4,8,20,0.08) 42%, rgba(5,10,24,0.82) 56%, rgba(4,8,20,0.96) 78%, rgba(4,8,20,0.99) 100%)",
        "accent": "#38BDF8",
        "accent_soft": "rgba(56, 189, 248, 0.16)",
        "accent_border": "rgba(56, 189, 248, 0.45)",
        "card_bg": "rgba(8, 15, 32, 0.78)",
        "card_border": "rgba(148, 163, 184, 0.24)",
        "text_main": "#F8FAFC",
        "text_muted": "#E2E8F0",
        "cta_bg": "linear-gradient(135deg, #0EA5E9 0%, #2563EB 100%)",
        "cta_text": "#FFFFFF",
        "cta_glow": "0 16px 48px rgba(14, 165, 233, 0.42)",
        "grid_color": "rgba(56, 189, 248, 0.045)",
    },
    "blackgarage": {
        "brand_name": "BLACK GARAGE",
        "tagline": "داستان و مهندسی خودرو",
        "handle": "@blackgarage.media",
        "bg": "radial-gradient(circle at 82% 16%, rgba(239,68,68,0.22), transparent 42%), radial-gradient(circle at 18% 78%, rgba(245,158,11,0.16), transparent 46%), linear-gradient(165deg, #09090B 0%, #141418 52%, #0A0A0D 100%)",
        "scrim": "linear-gradient(180deg, rgba(8,8,10,0.68) 0%, rgba(8,8,10,0.05) 24%, rgba(8,8,10,0.08) 42%, rgba(10,10,13,0.82) 56%, rgba(8,8,10,0.96) 78%, rgba(8,8,10,0.99) 100%)",
        "accent": "#EF4444",
        "accent_soft": "rgba(239, 68, 68, 0.17)",
        "accent_border": "rgba(239, 68, 68, 0.48)",
        "card_bg": "rgba(18, 18, 22, 0.80)",
        "card_border": "rgba(161, 161, 170, 0.24)",
        "text_main": "#FAFAFA",
        "text_muted": "#E4E4E7",
        "cta_bg": "linear-gradient(135deg, #EF4444 0%, #DC2626 55%, #B91C1C 100%)",
        "cta_text": "#FFFFFF",
        "cta_glow": "0 16px 48px rgba(239, 68, 68, 0.42)",
        "grid_color": "rgba(255, 255, 255, 0.035)",
    },
    "mohammadpooya": {
        "brand_name": "POOYA FX",
        "tagline": "ترید طلا و روانشناسی بازار",
        "handle": "@mohammadpooya.fx",
        "bg": "radial-gradient(circle at 78% 18%, rgba(245,158,11,0.20), transparent 44%), radial-gradient(circle at 20% 78%, rgba(16,185,129,0.12), transparent 46%), linear-gradient(165deg, #070709 0%, #12100B 52%, #08080A 100%)",
        "scrim": "linear-gradient(180deg, rgba(7,7,9,0.70) 0%, rgba(7,7,9,0.06) 24%, rgba(7,7,9,0.10) 42%, rgba(10,9,7,0.84) 56%, rgba(7,7,9,0.96) 78%, rgba(7,7,9,0.99) 100%)",
        "accent": "#F59E0B",
        "accent_soft": "rgba(245, 158, 11, 0.15)",
        "accent_border": "rgba(245, 158, 11, 0.46)",
        "card_bg": "rgba(18, 16, 12, 0.84)",
        "card_border": "rgba(245, 158, 11, 0.24)",
        "text_main": "#FFFBEB",
        "text_muted": "#E7E5E4",
        "cta_bg": "rgba(245, 158, 11, 0.14)",
        "cta_text": "#FDE68A",
        "cta_glow": "0 12px 36px rgba(0, 0, 0, 0.42)",
        "grid_color": "rgba(245, 158, 11, 0.04)",
    },
}


def find_browser() -> str:
    for candidate in BROWSER_CANDIDATES:
        if os.path.isabs(candidate) and os.path.exists(candidate):
            return candidate
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    raise FileNotFoundError("No Chromium/Chrome/Edge browser found for headless rendering.")


def font_url(filename: str) -> str:
    return (FONTS_DIR / filename).resolve().as_uri()


def build_body_html(spec: dict) -> str:
    brand_key = spec.get("brand", "darycheh")
    layout = spec.get("layout", "fact")
    headline = escape(spec.get("headline", ""))
    punchline = escape(spec.get("punchline", ""))
    body = escape(spec.get("body", "")).replace("\n", "<br/>")
    stat = escape(spec.get("stat", ""))
    stat_label = escape(spec.get("stat_label", ""))

    punch_html = f'<div class="punch-pill">{punchline}</div>' if punchline else ""

    if layout == "note":
        return f"""
        <div class="note-accent-bar"></div>
        <h1 class="headline headline-xl">{headline}</h1>
        {punch_html}
        <div class="main-card note-card">
          <p class="card-body note-body">{body}</p>
        </div>
        """

    if layout == "myth":
        myth = escape(spec.get("myth", ""))
        truth = escape(spec.get("truth", ""))
        truth_label = "واقعیت بازار" if brand_key == "mohammadpooya" else "واقعیت علمی"
        return f"""
        <h1 class="headline">{headline}</h1>
        {punch_html}
        <div class="split-stack">
          <div class="box box-myth">
            <div class="box-tag tag-myth">باور غلط</div>
            <div class="box-text">{myth}</div>
          </div>
          <div class="box box-truth">
            <div class="box-tag tag-truth">{truth_label}</div>
            <div class="box-text">{truth}</div>
          </div>
        </div>
        {f'<p class="subnote">{body}</p>' if body else ''}
        """

    if layout == "quiz":
        options = spec.get("options", [])
        opts_html = ""
        for idx, opt in enumerate(options, 1):
            persian_num = str(idx).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
            opts_html += f"""
            <div class="quiz-option">
              <span class="quiz-num">{persian_num}</span>
              <span class="quiz-label">{escape(str(opt))}</span>
            </div>
            """
        return f"""
        {f'<div class="stat-inline">{stat}</div>' if stat else ''}
        <h1 class="headline">{headline}</h1>
        {punch_html}
        {f'<p class="lead">{body}</p>' if body else ''}
        <div class="quiz-list">{opts_html}</div>
        """

    if layout == "question":
        prompt = escape(spec.get("prompt", body))
        return f"""
        <div class="quote-mark">“</div>
        <h1 class="headline headline-xl">{headline}</h1>
        {punch_html}
        <div class="main-card">
          <p class="card-body">{prompt}</p>
        </div>
        """

    stat_block = ""
    if stat:
        stat_block = f"""
        <div class="stat-card">
          <div class="stat-value">{stat}</div>
          {f'<div class="stat-label">{stat_label}</div>' if stat_label else ''}
        </div>
        """
    return f"""
    {stat_block}
    <h1 class="headline">{headline}</h1>
    {punch_html}
    <div class="main-card">
      <p class="card-body">{body}</p>
    </div>
    """


def build_html(spec: dict) -> str:
    brand_key = spec.get("brand", "darycheh")
    theme = THEMES[brand_key]
    badge = escape(spec.get("badge", theme["tagline"]))
    raw_cta = (spec.get("cta") or "").strip()
    cta_class = "cta-bar cta-subtle" if brand_key == "mohammadpooya" else "cta-bar"
    cta_html = f'<div class="{cta_class}">{escape(raw_cta)}</div>' if raw_cta else ""
    source = escape(spec.get("source", ""))
    bg_image = spec.get("bg_image", "")
    bg_shift_y = int(spec.get("bg_shift_y", 0))
    has_bg = bool(bg_image and os.path.exists(bg_image))
    bg_img_html = ""
    if has_bg:
        bg_uri = Path(bg_image).resolve().as_uri()
        shift_style = f' style="transform: translateY({bg_shift_y}px);"' if bg_shift_y else ""
        bg_img_html = f'<img class="bg-photo" src="{bg_uri}" alt=""{shift_style} /><div class="bg-scrim"></div>'

    content_html = build_body_html(spec)
    stage_align = "flex-end" if has_bg else "center"
    stage_pad_bottom = "44px" if (has_bg and not raw_cta) else ("28px" if has_bg else "20px")

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8" />
<style>
  @font-face {{ font-family: 'Vazirmatn'; src: url('{font_url("Vazirmatn-Regular.ttf")}') format('truetype'); font-weight: 400; }}
  @font-face {{ font-family: 'Vazirmatn'; src: url('{font_url("Vazirmatn-SemiBold.ttf")}') format('truetype'); font-weight: 600; }}
  @font-face {{ font-family: 'Vazirmatn'; src: url('{font_url("Vazirmatn-Bold.ttf")}') format('truetype'); font-weight: 700; }}
  @font-face {{ font-family: 'Vazirmatn'; src: url('{font_url("Vazirmatn-Black.ttf")}') format('truetype'); font-weight: 900; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px; height: 1920px; overflow: hidden;
    font-family: 'Vazirmatn', sans-serif;
    background: {theme['bg']}; color: {theme['text_main']}; position: relative;
  }}
  .bg-photo {{
    position: absolute; inset: 0; width: 1080px; height: 1920px;
    object-fit: cover; object-position: center top; filter: contrast(1.06) saturate(1.08);
  }}
  .bg-scrim {{ position: absolute; inset: 0; background: {theme['scrim']}; }}
  .grid-overlay {{
    position: absolute; inset: 0;
    background-image: linear-gradient({theme['grid_color']} 1px, transparent 1px), linear-gradient(90deg, {theme['grid_color']} 1px, transparent 1px);
    background-size: 64px 64px;
    mask-image: radial-gradient(circle at center, black 35%, transparent 90%);
  }}
  .frame-accent-top {{
    position: absolute; top: 232px; left: 72px; right: 72px; height: 3px;
    background: linear-gradient(90deg, transparent, {theme['accent']}, transparent); opacity: 0.78;
  }}
  .safe-area {{
    position: absolute; top: 260px; bottom: 268px; left: 74px; right: 74px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top-bar {{ display: flex; align-items: center; justify-content: space-between; gap: 20px; }}
  .brand-pill {{
    display: inline-flex; align-items: center; gap: 14px; padding: 13px 26px; border-radius: 999px;
    background: rgba(10, 14, 26, 0.72); border: 2px solid {theme['accent_border']};
    backdrop-filter: blur(14px); font-size: 27px; font-weight: 700; color: {theme['accent']};
    box-shadow: 0 8px 28px rgba(0,0,0,0.35);
  }}
  .brand-dot {{ width: 14px; height: 14px; border-radius: 50%; background: {theme['accent']}; box-shadow: 0 0 18px {theme['accent']}; }}
  .brand-name {{ font-size: 26px; font-weight: 800; color: {theme['text_main']}; opacity: 0.9; text-shadow: 0 4px 18px rgba(0,0,0,0.65); }}
  .center-stage {{ flex: 1; display: flex; flex-direction: column; justify-content: {stage_align}; gap: 28px; padding: 18px 0 {stage_pad_bottom} 0; }}
  .note-accent-bar {{
    width: 96px; height: 6px; border-radius: 999px;
    background: linear-gradient(90deg, {theme['accent']}, transparent);
  }}
  .stat-card {{
    align-self: flex-start; padding: 20px 34px; border-radius: 26px;
    background: rgba(10, 14, 26, 0.78); border: 2px solid {theme['accent_border']}; backdrop-filter: blur(16px);
  }}
  .stat-value {{ font-size: 84px; font-weight: 900; line-height: 1.05; color: {theme['accent']}; }}
  .stat-label {{ margin-top: 8px; font-size: 27px; font-weight: 600; color: {theme['text_main']}; }}
  .stat-inline {{
    align-self: flex-start; padding: 10px 24px; border-radius: 16px;
    background: {theme['accent_soft']}; border: 2px solid {theme['accent_border']};
    font-size: 28px; font-weight: 900; color: {theme['accent']};
  }}
  .headline {{ font-size: 62px; font-weight: 900; line-height: 1.36; color: {theme['text_main']}; text-shadow: 0 10px 36px rgba(0,0,0,0.75); }}
  .headline-xl {{ font-size: 68px; line-height: 1.34; }}
  .punch-pill {{
    align-self: flex-start; padding: 16px 30px; border-radius: 22px;
    background: {theme['accent_soft']}; border: 2px solid {theme['accent']};
    font-size: 38px; font-weight: 900; color: {theme['accent']}; box-shadow: 0 10px 32px rgba(0,0,0,0.4);
  }}
  .quote-mark {{ font-size: 120px; line-height: 0.6; font-weight: 900; color: {theme['accent']}; opacity: 0.6; }}
  .main-card {{
    background: {theme['card_bg']}; border: 2px solid {theme['card_border']};
    border-right: 8px solid {theme['accent']}; border-radius: 28px; padding: 34px 38px;
    backdrop-filter: blur(18px); box-shadow: 0 20px 56px rgba(0,0,0,0.48);
  }}
  .note-card {{ padding: 44px 46px; }}
  .card-body {{ font-size: 35px; font-weight: 600; line-height: 1.72; color: {theme['text_muted']}; }}
  .note-body {{ font-size: 39px; font-weight: 600; line-height: 1.84; color: {theme['text_main']}; }}
  .lead {{ font-size: 35px; font-weight: 700; line-height: 1.62; color: {theme['text_muted']}; text-shadow: 0 4px 20px rgba(0,0,0,0.65); }}
  .split-stack {{ display: flex; flex-direction: column; gap: 22px; }}
  .box {{ border-radius: 26px; padding: 28px 34px; background: {theme['card_bg']}; border: 2px solid {theme['card_border']}; backdrop-filter: blur(16px); }}
  .box-myth {{ border-right: 8px solid #F43F5E; background: rgba(244, 63, 94, 0.12); }}
  .box-truth {{ border-right: 8px solid #10B981; background: rgba(16, 185, 129, 0.13); }}
  .box-tag {{ display: inline-block; font-size: 25px; font-weight: 800; padding: 6px 18px; border-radius: 999px; margin-bottom: 12px; }}
  .tag-myth {{ background: rgba(244, 63, 94, 0.24); color: #FDA4AF; }}
  .tag-truth {{ background: rgba(16, 185, 129, 0.24); color: #6EE7B7; }}
  .box-text {{ font-size: 34px; font-weight: 700; line-height: 1.56; color: #F8FAFC; }}
  .subnote {{ font-size: 30px; font-weight: 600; line-height: 1.6; color: {theme['text_muted']}; }}
  .quiz-list {{ display: flex; flex-direction: column; gap: 18px; }}
  .quiz-option {{
    display: flex; align-items: center; gap: 22px; padding: 24px 30px; border-radius: 24px;
    background: {theme['card_bg']}; border: 2px solid {theme['accent_border']};
    backdrop-filter: blur(18px); box-shadow: 0 14px 36px rgba(0,0,0,0.45);
  }}
  .quiz-num {{
    width: 60px; height: 60px; flex-shrink: 0; border-radius: 18px;
    background: {theme['accent']}; color: #FFFFFF; font-size: 34px; font-weight: 900;
    display: flex; align-items: center; justify-content: center; box-shadow: 0 6px 18px rgba(0,0,0,0.35);
  }}
  .quiz-label {{ font-size: 36px; font-weight: 800; line-height: 1.42; color: #FFFFFF; }}
  .bottom-block {{ display: flex; flex-direction: column; gap: 18px; }}
  .cta-bar {{
    padding: 26px 34px; border-radius: 26px; background: {theme['cta_bg']};
    border: 2px solid rgba(255,255,255,0.28); text-align: center;
    font-size: 32px; font-weight: 900; line-height: 1.45; color: {theme['cta_text']};
    box-shadow: {theme['cta_glow']};
  }}
  .cta-subtle {{
    padding: 22px 32px; border-radius: 22px;
    border: 2px solid {theme['accent_border']};
    backdrop-filter: blur(14px);
    font-size: 30px; font-weight: 700;
  }}
  .footer-meta {{
    display: flex; justify-content: space-between; align-items: center;
    font-size: 24px; font-weight: 600; color: {theme['text_muted']}; opacity: 0.78; padding: 0 8px;
    border-top: 1px solid rgba(255,255,255,0.08); padding-top: 16px;
  }}
  .handle {{ direction: ltr; unicode-bidi: isolate; }}
</style>
</head>
<body>
  {bg_img_html}
  <div class="grid-overlay"></div>
  <div class="frame-accent-top"></div>
  <div class="safe-area">
    <div class="top-bar">
      <div class="brand-pill"><span class="brand-dot"></span><span>{badge}</span></div>
      <div class="brand-name">{escape(theme['brand_name'])}</div>
    </div>
    <div class="center-stage">{content_html}</div>
    <div class="bottom-block">
      {cta_html}
      <div class="footer-meta">
        <span>{source}</span>
        <span class="handle">{escape(theme['handle'])}</span>
      </div>
    </div>
  </div>
</body>
</html>
"""


def convert_png_to_jpeg(png_path: Path, jpg_path: Path, quality: int = 93) -> None:
    try:
        from PIL import Image
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            if rgb.size != (1080, 1920):
                rgb = rgb.resize((1080, 1920), Image.LANCZOS)
            rgb.save(jpg_path, format="JPEG", quality=quality, optimize=True)
        return
    except ImportError:
        pass

    ps_script = f"""
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile('{str(png_path)}')
try {{
    $encoder = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object {{ $_.MimeType -eq 'image/jpeg' }}
    $params = New-Object System.Drawing.Imaging.EncoderParameters(1)
    $params.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]{quality})
    $img.Save('{str(jpg_path)}', $encoder, $params)
}} finally {{
    $img.Dispose()
}}
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], check=True, capture_output=True, text=True)


def render_story(spec: dict, out_jpg: Path) -> None:
    html = build_html(spec)
    browser = find_browser()
    out_jpg.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_file = tmp / "story.html"
        png_file = tmp / "story.png"
        html_file.write_text(html, encoding="utf-8")

        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--window-size=1080,1920",
            f"--screenshot={str(png_file)}",
            html_file.resolve().as_uri(),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
        if not png_file.exists():
            raise RuntimeError("Headless browser did not produce PNG screenshot.")
        convert_png_to_jpeg(png_file, out_jpg, quality=93)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python render_story.py <spec.json> <output.jpg>", file=sys.stderr)
        sys.exit(1)
    spec_data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    render_story(spec_data, Path(sys.argv[2]))
