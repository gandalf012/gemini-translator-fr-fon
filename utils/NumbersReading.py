"""Conversion d'un entier en mots Fon (Fɔ̀ngbè) — système vigésimal.

`convert(num)` rend l'entier `num` en toutes lettres fon. Système base 20 :
- paliers nommés (ko=20, kanɖé=40 … afɔwó=2000),
- composition additive (`-nukún-` pour les petites unités, juxtaposition palier+reste),
- multiplicateurs d'échelle : děgba=4000, adɔ̌kpo=20000, lǐvi=10^6, lǐva=10^9.
"""

units = ("vɔ̌", 'ɖokpó', 'we', 'atɔn', 'ɛnɛ', 'atɔ́ɔ́n', 'ayizɛ́n', 'tɛ́nwe', 'tántɔn',
         'tɛ́nnɛ', 'wǒ', 'wǒ-ɖokpó', 'wěwe', 'wǎtɔn', 'wɛnɛ', 'afɔtɔn',
         'afɔtɔn-nukún-ɖokpó', 'afɔtɔn-nukún-we', 'afɔtɔn-nukún-atɔn', 'afɔtɔn-nukún-ɛnɛ')

tens = ("", 'ko', 'koatɔ́n', 'gban', 'gbantɔ́n', 'kanɖé', 'kanwe', 'kantɔn', 'kɛnnɛ',
        'afɔɖé', 'afɔwe', 'nǔwɔntɔn', 'afɛnɛ', 'afatɔ́n', 'afayizɛ́n', 'afɔtɛ́nwe',
        'afɔtántɔn', 'afɔtɛ́nnɛ', 'afɔwó', 'děgba', 'adɔ̌kpo')


def convert(num):
    if num < 0:
        return "minus " + convert(-num)

    if num < 20:
        return units[num]

    if num < 25:
        unit = num % 20
        return tens[1] if unit == 0 else tens[1] + '-nukún-' + units[unit]

    if num < 30:
        unit = num % 25
        return tens[2] if unit == 0 else tens[2] + '-nukún-' + units[unit]

    if num < 35:
        unit = num % 30
        return tens[3] if unit == 0 else tens[3] + '-nukún-' + units[unit]

    if num < 40:
        unit = num % 35
        return tens[4] if unit == 0 else tens[4] + '-nukún-' + units[unit]

    # paliers à juxtaposition (palier + reste), reste rendu récursivement
    for hi, base, idx in ((80, 40, 4), (120, 80, 5), (160, 120, 6), (200, 160, 7),
                          (400, 200, 8), (600, 400, 9), (800, 600, 10), (1000, 800, 11),
                          (1200, 1000, 12), (1400, 1200, 13), (1600, 1400, 14),
                          (1800, 1600, 15), (2000, 1800, 16), (4000, 2000, 17)):
        if num < hi:
            ten = tens[num // base + idx]
            unit = num % base
            return ten if unit == 0 else ten + ' ' + convert(unit)

    # multiplicateurs d'échelle : <palier> <facteur> [reste]
    for hi, base, idx in ((20000, 4000, 19), (1000000, 20000, 20)):
        if num < hi:
            ten = tens[idx]
            unit = num % base
            head = ten + ' ' + convert(num // base)
            return head if unit == 0 else head + ' ' + convert(unit)

    if num < 1000000000:
        q, r = divmod(num, 1000000)
        head = 'lǐvi ' + convert(q)
        return head if r == 0 else head + ' ' + convert(r)

    q, r = divmod(num, 1000000000)
    head = 'lǐva ' + convert(q)
    return head if r == 0 else head + ' ' + convert(r)
