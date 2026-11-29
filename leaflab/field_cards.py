from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps


def share_card(title, cards, footer, calibration=None):
    image = Image.new("RGB", (1080, 560), "#142b25")
    draw = ImageDraw.Draw(image)

    def label(x, y, text, size, fill="#eef2e8", width=1016):
        font = ImageFont.load_default(size=size)
        text = str(text).replace("\n", " ")
        if draw.textlength(text, font=font) > width:
            while text and draw.textlength(text + "…", font=font) > width:
                text = text[:-1]
            text += "…"
        draw.text((x, y), text, font=font, fill=fill)

    label(32, 18, "LeafLab  /  Anthurium growth journal", 18, "#a3c1a8")
    label(32, 48, title, 36)
    decoded = []
    for _, _, content in cards[:3]:
        if content:
            with Image.open(BytesIO(content)) as source:
                decoded.append(source.convert("RGB"))
        else:
            decoded.append(None)
    scales = [
        min(312 / width_cm, 264 / (width_cm * photo.height / photo.width))
        for photo, width_cm in zip(decoded, calibration or (), strict=False)
        if photo is not None and width_cm is not None
    ]
    common_scale = min(scales) if scales else None
    for index, (caption, detail, _) in enumerate(cards[:3]):
        x = 32 + 344 * index
        draw.rounded_rectangle((x, 115, x + 328, 485), radius=14, fill="#203d35")
        original = decoded[index]
        if original:
            width_cm = calibration[index] if calibration else None
            if common_scale and width_cm:
                width = max(1, round(common_scale * width_cm))
                height = max(1, round(width * original.height / original.width))
                photo = original.resize((width, height), Image.Resampling.LANCZOS)
            else:
                photo = ImageOps.contain(original, (312, 264))
            image.paste(
                photo, (x + (328 - photo.width) // 2, 126 + (264 - photo.height) // 2)
            )
        else:
            label(x + 20, 253, "No photo", 22, "#a3c1a8", 288)
        label(x + 16, 404, caption, 24, width=296)
        label(x + 16, 446, detail, 16, "#a3c1a8", 296)
    label(32, 506, footer, 17, "#a3c1a8")
    result = BytesIO()
    image.save(result, format="PNG", optimize=True)
    return result.getvalue()
