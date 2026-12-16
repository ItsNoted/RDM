"""Publisher-linked metadata for first launch. No reading files ship with the app."""

ART = '/static/starter-magazine-covers/'
STARTER_MAGAZINES = (
    ('https://spinoff.nasa.gov/spinoff/archives', 'NASA Spinoff', '2025 Edition', '2025',
     'https://ntts-prod.s3.amazonaws.com/t2p/prod/spinoff/NASA.Spinoff_2025_508.pdf',
     ART+'nasa-spinoff-2025.webp', 'https://spinoff.nasa.gov/Spinoff_2025_Release',
     'NASA research and inventions in everyday use.'),
    ('https://magazine.raspberrypi.com/issues', 'The MagPi', 'Issue 100', '2020-12',
     'https://magazine.raspberrypi.com/issues/100/pdf/download',
     ART+'a39391cbdb5c2cd8b116156b.webp', 'https://magazine.raspberrypi.com/issues/100',
     'Raspberry Pi projects, tutorials, and hardware reviews.'),
    ('https://sanctuaries.noaa.gov/magazine/', 'Earth Is Blue', 'Volume 3', '2018-06',
     'https://sanctuaries.noaa.gov/media/mag/2018-earth-is-blue-magazine-v3.pdf',
     ART+'d8b06ac6b7e24c456b7faa0c.webp', 'https://sanctuaries.noaa.gov/magazine/3/',
     'Ocean wildlife, conservation, and fieldwork in America’s marine sanctuaries.'),
    ('https://www.loc.gov/lcm/', 'Library of Congress Magazine', 'November/December 2026', '2026-12',
     'https://www.loc.gov/lcm/pdf/LCM_2026_1112.pdf',
     ART+'83b0bfb6db09766b31f0dde1.webp', 'https://www.loc.gov/lcm/',
     'American history and culture told through the Library’s collections.'),
    ('https://www.freecarmag.com/digital-magazine-archive', 'Free Car Mag', 'Issue 163', '',
     'https://cdn.lumara.digital/freecarmag/magazine/Free-Car-Mag-163.pdf',
     ART+'459ea7970670b46bea9c50e2.webp', 'https://www.freecarmag.com/digital-magazine-archive',
     'Motoring news, road tests, and car culture.'),
)
STARTER_MAGAZINE_ART = frozenset(issue[5] for issue in STARTER_MAGAZINES)
