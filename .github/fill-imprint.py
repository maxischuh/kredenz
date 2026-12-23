"""Puts the operator's address into the legal notice while the website is published.

The details are repository secrets, so they never enter the public history. They are written as character
references: browsers and screen readers show them normally, simple address collectors do not find them.
"""
import os
import sys
from pathlib import Path

site = Path(sys.argv[1])
values = {name: os.environ.get(f'IMPRINT_{name}', '').strip() for name in ('STREET', 'TOWN', 'EMAIL')}
missing = [f'IMPRINT_{name}' for name, value in values.items() if not value]
if missing:
    sys.exit(f'Set these repository secrets first, the legal notice needs them: {", ".join(missing)}')
for page in (site / 'impressum.html', site / 'de/impressum.html'):
    text = page.read_text()
    for name, value in values.items():
        assert text.count(f'{{{{{name}}}}}') == 1, f'{page} must contain {name} once'
        text = text.replace(f'{{{{{name}}}}}', ''.join(f'&#{ord(character)};' for character in value))
    page.write_text(text)
