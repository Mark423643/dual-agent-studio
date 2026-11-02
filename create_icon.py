from PIL import Image, ImageDraw, ImageFilter, ImageChops
import math
import os

def create_studio_icon():
    canvas_size = 512
    # Точная калибровка под Tile Icons California (82.0% контент)
    # 256x256: bbox=(23, 23, 233, 233), content=210px
    # 200x200: bbox=(18, 18, 183, 183), content=165px
    pad = 52
    radius = int((canvas_size - 2 * pad) * 0.238)  # 97 px

    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Маска сквиркла
    mask = Image.new("L", (canvas_size, canvas_size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([pad, pad, canvas_size - pad, canvas_size - pad], radius=radius, fill=255)

    # 1. Скругленный фон (squircle) с темным графитовым градиентом
    draw.rounded_rectangle(
        [pad, pad, canvas_size - pad, canvas_size - pad],
        radius=radius,
        fill=(18, 21, 30, 255)
    )

    # 2. Неоновый двойной бордер: слева оранжевый Claude, справа синий Gemini
    border_img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(border_img)

    b_pad = pad + 4
    b_radius = radius - 4
    bdraw.arc([b_pad, b_pad, canvas_size - b_pad, canvas_size - b_pad], start=90, end=270, fill=(234, 88, 12, 255), width=7)
    bdraw.arc([b_pad, b_pad, canvas_size - b_pad, canvas_size - b_pad], start=270, end=90, fill=(59, 130, 246, 255), width=7)
    img.alpha_composite(border_img)

    # 3. Центральная композиция: Двойная энергия (Молния + Символ Дуэта)
    bolt_pts = [
        (278, 98),
        (170, 264),
        (255, 264),
        (228, 416),
        (362, 238),
        (274, 238),
        (318, 98)
    ]

    # Слой неонового свечения (Glow), ограниченный маской сквиркла
    glow_layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)

    gdraw.ellipse([152, 206, 276, 330], fill=(234, 88, 12, 110))
    gdraw.ellipse([242, 170, 366, 294], fill=(59, 130, 246, 120))
    glow_blurred = glow_layer.filter(ImageFilter.GaussianBlur(30))
    glow_blurred.putalpha(ImageChops.multiply(glow_blurred.getchannel("A"), mask))
    img.alpha_composite(glow_blurred)

    # Внешний контур молнии
    draw.polygon(bolt_pts, fill=(245, 158, 11, 255), outline=(255, 255, 255, 240), width=5)

    # Внутреннее светлое ядро молнии
    inner_bolt = [
        (280, 120),
        (196, 255),
        (264, 255),
        (242, 380),
        (335, 247),
        (274, 247),
        (306, 120)
    ]
    draw.polygon(inner_bolt, fill=(255, 255, 255, 255))

    # Гарантируем чистоту краев (без размытия наружу)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), mask))

    # Сгенерировать многослойный .ico файл с иконками от 256x256 до 16x16
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    icon_images = [img.resize(s, Image.Resampling.LANCZOS) for s in sizes]

    icon_images[0].save(
        "icon.ico",
        format="ICO",
        sizes=sizes,
        append_images=icon_images[1:]
    )
    print("[+] Файл icon.ico успешно сгенерирован со всеми оверлеями и размерами!")

    # Также сохраняем в док MyDockFinder
    dock_png_dir = r"E:\Program Files (x86)\Steam\steamapps\common\MyDockFinder\png"
    dock_runpng_dir = r"E:\Program Files (x86)\Steam\steamapps\common\MyDockFinder\runpng"
    if os.path.exists(dock_png_dir):
        img.resize((256, 256), Image.Resampling.LANCZOS).save(os.path.join(dock_png_dir, "dualagentstudio.png"))
    if os.path.exists(dock_runpng_dir):
        img.resize((200, 200), Image.Resampling.LANCZOS).save(os.path.join(dock_runpng_dir, "dualagentstudio.png"))
    print("[+] Иконки для MyDockFinder (png и runpng) успешно обновлены!")

if __name__ == "__main__":
    create_studio_icon()
