"""Screen themes: 밝게·어둡게 and four 포인트 색. Pure, so the palettes are a test.

style.py stays the light palette and the only one the workbook reads; everything here
is the screens' alone. A page names a colour as `var(--token)` and never as a hex, so
switching a theme is one class on <html> and nothing on the server: the choice lives in
the browser's localStorage, exactly as the sidebar's fold does, and THEME_BOOT applies
it from the head before anything paints.
"""
import json
import re

from .style import (CALM, LINK, SOON, TDS_BLUE_50, TDS_BLUE_300, TDS_BLUE_600,
                    TDS_GREEN_500, TDS_GREY_50, TDS_GREY_100, TDS_GREY_150, TDS_GREY_200,
                    TDS_GREY_700, TDS_GREY_900, URGENT, css_color)

THEME_KEY = 'ma-theme'
ACCENT_KEY = 'ma-accent'
MODES = (('light', '밝게'), ('dark', '어둡게'), ('system', '시스템 설정'))
DEFAULT_MODE = 'light'

# The neutrals and the three status hues. Light is style.py's TDS palette verbatim; the
# dark column is the same cool grey (hue 254) walked down the lightness axis, written as
# the OKLCH it came from. The status hues are lifted rather than reused: TDS red-500 and
# green-500 are tuned for a white card and sink into a dark one (green-500 reads 1.6:1).
LIGHT = {
    'ink': css_color(TDS_GREY_900), 'subtle': css_color(TDS_GREY_700),
    'muted': css_color(CALM),
    'bg': css_color(TDS_GREY_50), 'card': '#FFFFFF', 'sunken': css_color(TDS_GREY_100),
    'line': css_color(TDS_GREY_200), 'hair': css_color(TDS_GREY_150),
    # The four greys THEME used to spell out by hand: a hover ground, a border that
    # has to read on a hover, and the scrollbar thumb at rest and under the pointer.
    'hover': '#EEF0F3', 'line-strong': '#D7D8DC', 'thumb': '#D9DADE',
    'thumb-hover': '#C6C8CE',
    'urgent': css_color(URGENT), 'soon': css_color(SOON), 'ok': css_color(TDS_GREEN_500),
    # The toast's and the tooltip's ground. It is dark in both themes — a light toast
    # over a dark page is a hole in it — so its text and icons need no second set.
    'inverse': css_color(TDS_GREY_900),
}
DARK = {
    'ink': '#E6EAEF',          # oklch(0.935 0.008 254)
    'subtle': '#B5BBC4',       # oklch(0.790 0.014 254)
    'muted': '#868D96',        # oklch(0.640 0.016 254) — 5.2:1 on the card
    'bg': '#0B1015',           # oklch(0.170 0.014 254)
    'card': '#141A21',         # oklch(0.215 0.016 254)
    'sunken': '#1D232B',       # oklch(0.255 0.017 254)
    'line': '#2A3139',         # oklch(0.310 0.017 254)
    'hair': '#222830',         # oklch(0.275 0.016 254)
    'hover': '#20272F',        # oklch(0.270 0.018 254)
    'line-strong': '#3C434C',  # oklch(0.380 0.018 254)
    'thumb': '#414851',        # oklch(0.400 0.018 254)
    'thumb-hover': '#575E68',  # oklch(0.480 0.018 254)
    'urgent': '#FA686A',       # oklch(0.700 0.180 22)
    'soon': '#FF9F3F',         # oklch(0.790 0.160 60)
    'ok': '#55CC84',           # oklch(0.760 0.150 154)
    'inverse': '#2E3641',      # oklch(0.330 0.022 254)
}

# 포인트 색. Each is (name, light, dark), and each of those carries the same five:
# the brand fill, its pressed step, the wash a selected row sits on, the rule round that
# wash, and the 일별 처리량 ramp (trend-1 → trend-3, faint to strong). Blue light is the
# product's rendered blue from style.py and nothing else; the others hold its lightness
# and chroma and turn the hue. In the dark the ramp runs the other way round — the
# strong end is the *light* one, because on a dark card that is the step that stands out.
ACCENTS = {
    'blue': ('파랑', {
        'brand': css_color(LINK), 'brand-press': css_color(TDS_BLUE_600),
        'brand-soft': css_color(TDS_BLUE_50), 'brand-line': '#D8E3FB',
        'trend-1': css_color(TDS_BLUE_300), 'trend-2': css_color(LINK),
        'trend-3': css_color(TDS_BLUE_600),
    }, {
        'brand': '#478DF5', 'brand-press': '#3177DC',         # oklch(0.65/0.58 0.17 258)
        'brand-soft': '#1B2C44', 'brand-line': '#253D61',     # oklch(0.29/0.36 0.05-0.07)
        'trend-1': '#345687', 'trend-2': '#478DF5', 'trend-3': '#A6CDFF',
    }),
    'pink': ('핑크', {
        'brand': '#D8488C', 'brand-press': '#B82771',         # oklch(0.62/0.53 0.19 355)
        'brand-soft': '#FFEEF4', 'brand-line': '#F9D4E1',
        'trend-1': '#E496B4', 'trend-2': '#D8488C', 'trend-3': '#B82771',
    }, {
        'brand': '#DB5B94', 'brand-press': '#C3457F',
        'brand-soft': '#3F202D', 'brand-line': '#592C3F',
        'trend-1': '#7B3E58', 'trend-2': '#DB5B94', 'trend-3': '#FAB2CD',
    }),
    'purple': ('보라', {
        'brand': '#9964E5', 'brand-press': '#7F47C7',         # oklch(0.62/0.53 0.19 300)
        'brand-soft': '#F5F0FF', 'brand-line': '#E4DAFA',
        'trend-1': '#BBA3E8', 'trend-2': '#9964E5', 'trend-3': '#7F47C7',
    }, {
        'brand': '#A072E6', 'brand-press': '#8B5DCE',
        'brand-soft': '#2F2540', 'brand-line': '#43345C',
        'trend-1': '#5D4980', 'trend-2': '#A072E6', 'trend-3': '#D3BEFD',
    }),
    'teal': ('청록', {
        # Lower lightness than the others: at 0.62 a white label on it reads 3.4:1.
        'brand': '#008C8D', 'brand-press': '#007172',         # oklch(0.575/0.49 0.11 195)
        'brand-soft': '#E3F8F8', 'brand-line': '#BEEAE9',
        'trend-1': '#70C1C1', 'trend-2': '#008C8D', 'trend-3': '#007172',
    }, {
        'brand': '#00A4A5', 'brand-press': '#008F8F',
        'brand-soft': '#003333', 'brand-line': '#004848',
        'trend-1': '#006465', 'trend-2': '#00A4A5', 'trend-3': '#7FDDDD',
    }),
}
DEFAULT_ACCENT = 'blue'

# 메모 paper, by colour key: (light ground, light edge, dark ground, dark edge). The
# light pair is what the wall always drew; the dark pair keeps the hue and gives up the
# lightness, because a pastel card under light text is the one thing on a dark page
# nobody can read.
NOTE_PAPER = {
    'yellow': ('#FDF3D0', '#E8D49A', '#2F2A15', '#514723'),
    'pink': ('#FCE4EA', '#EFB9C8', '#392329', '#603B46'),
    'green': ('#E2F3E8', '#A8D7BB', '#1C2F22', '#2E513B'),
    'blue': ('#E2EEFC', '#A9C9F2', '#1D2B3B', '#304A64'),
    'purple': ('#ECE6FB', '#C3B4EF', '#2B273A', '#4A4262'),
    'gray': ('#EEF0F3', '#CDD0D6', '#262B30', '#424850'),
}

# Shadows are navy at a low alpha on a light page and nearly black, stronger, on a dark
# one: a 4% navy shadow on #0B1015 is not there at all.
SHADOWS = {
    'light': {
        'shadow-1': '0 1px 2px rgba(1,10,37,.04), 0 1px 1px rgba(1,10,37,.04)',
        'shadow-2': '0 4px 12px rgba(1,10,37,.06), 0 1px 2px rgba(1,10,37,.04)',
        'shadow-3': '0 12px 32px rgba(1,10,37,.10), 0 2px 6px rgba(1,10,37,.06)',
        'shadow-toast': '0 8px 24px rgba(1,10,37,.16)',
    },
    'dark': {
        'shadow-1': '0 1px 2px rgba(0,0,0,.30), 0 1px 1px rgba(0,0,0,.24)',
        'shadow-2': '0 4px 12px rgba(0,0,0,.36), 0 1px 2px rgba(0,0,0,.28)',
        'shadow-3': '0 12px 32px rgba(0,0,0,.48), 0 2px 6px rgba(0,0,0,.32)',
        'shadow-toast': '0 8px 24px rgba(0,0,0,.50)',
    },
}

VAR = re.compile(r'var\(--([a-z0-9-]+)\)')


def var(token):
    """How a page names a colour: never the hex, always the token."""
    return f'var(--{token})'


def palette(mode='light', accent=DEFAULT_ACCENT):
    """Every token's hex for one theme. The one place a 'var(--x)' has an answer."""
    dark = mode == 'dark'
    _, light_accent, dark_accent = ACCENTS.get(accent, ACCENTS[DEFAULT_ACCENT])
    values = dict(DARK if dark else LIGHT)
    values.update(dark_accent if dark else light_accent)
    for key, (ground, edge, dark_ground, dark_edge) in NOTE_PAPER.items():
        values[f'note-{key}'] = dark_ground if dark else ground
        values[f'note-{key}-edge'] = dark_edge if dark else edge
    return values


def resolve(color, mode='light', accent=DEFAULT_ACCENT):
    """'var(--brand)' → '#3182F6' for one theme; anything else comes back unchanged."""
    values = palette(mode, accent)
    return VAR.sub(lambda found: values.get(found.group(1), found.group(0)), str(color))


def declarations(values):
    return ' '.join(f'--{key}:{value};' for key, value in values.items())


def theme_css():
    """The token blocks THEME opens with: light on :root, the rest by class.

    `data-accent` is an attribute and `ma-dark` a class so the two compose: a dark pink
    needs both, and its block is listed after either alone so it wins on order.
    """
    blocks = [':root { ' + declarations({**palette('light'), **SHADOWS['light']}) + ' }',
              'html.ma-dark { color-scheme:dark; '
              + declarations({**palette('dark'), **SHADOWS['dark']}) + ' }']
    for key, (_, light_accent, dark_accent) in ACCENTS.items():
        if key == DEFAULT_ACCENT:
            continue
        blocks.append(f'html[data-accent="{key}"] {{ {declarations(light_accent)} }}')
    for key, (_, light_accent, dark_accent) in ACCENTS.items():
        if key == DEFAULT_ACCENT:
            continue
        blocks.append(f'html.ma-dark[data-accent="{key}"] {{ {declarations(dark_accent)} }}')
    return '\n'.join(blocks)


# Runs in the head, before Vue mounts, so a dark page never flashes white first. It also
# owns 시스템 설정: the media query is asked here and listened to, so Windows switching
# to dark at sunset turns an open window with it. Quasar's own dark flag is set once the
# app exists — its menus, inputs and dialogs draw their own surfaces and only listen to
# that — and the custom event is how a page with a canvas hears it has to repaint.
THEME_BOOT = f"""<script>
(function () {{
  var root = document.documentElement;
  var query = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  function read(key, fallback) {{
    try {{ return localStorage.getItem(key) || fallback; }} catch (err) {{ return fallback; }}
  }}
  function quasar(dark) {{
    if (window.Quasar && Quasar.Dark && document.querySelector('#app')
        && document.querySelector('#app').__vue_app__) {{
      try {{ Quasar.Dark.set(dark); }} catch (err) {{}}
      return;
    }}
    setTimeout(function () {{ quasar(dark); }}, 30);
  }}
  window.maApplyTheme = function () {{
    var mode = read('{THEME_KEY}', '{DEFAULT_MODE}');
    var dark = mode === 'dark' || (mode === 'system' && !!query && query.matches);
    root.classList.toggle('ma-dark', dark);
    var accent = read('{ACCENT_KEY}', '{DEFAULT_ACCENT}');
    if (accent === '{DEFAULT_ACCENT}') root.removeAttribute('data-accent');
    else root.setAttribute('data-accent', accent);
    quasar(dark);
    window.dispatchEvent(new Event('ma-theme'));
  }};
  window.maSetTheme = function (key, value) {{
    try {{ localStorage.setItem(key, value); }} catch (err) {{}}
    window.maApplyTheme();
  }};
  window.maPaint = function (value) {{
    var style = getComputedStyle(root);
    return String(value).replace(/var\\(--([a-z0-9-]+)\\)/g, function (all, name) {{
      return style.getPropertyValue('--' + name).trim() || all;
    }});
  }};
  if (query && query.addEventListener)
    query.addEventListener('change', function () {{
      if (read('{THEME_KEY}', '{DEFAULT_MODE}') === 'system') window.maApplyTheme();
    }});
  window.maApplyTheme();
}})();
</script>"""


def chart_colors(option):
    """An ECharts option with every 'var(--x)' handed to the browser to resolve.

    A canvas cannot read a CSS variable, so a string holding one becomes nicegui's
    dynamic ':key', which the echart element evaluates on every setOption — through
    maPaint(), which asks the page for the token's value at that moment. Pure, and it
    copies, so the option builders keep returning what the tests read.
    """
    if isinstance(option, dict):
        shaped = {}
        for key, value in option.items():
            if isinstance(value, str) and VAR.search(value):
                shaped[f':{key}'] = f'maPaint({json.dumps(value)})'
            else:
                shaped[key] = chart_colors(value)
        return shaped
    if isinstance(option, list):
        return [chart_colors(item) for item in option]
    return option
