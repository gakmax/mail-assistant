"""밝게·어둡게·포인트 색: every token answered in every theme, and readable there."""
import re
import unittest
from pathlib import Path

from mail_assistant import webui
from mail_assistant.theme import (ACCENTS, DARK, LIGHT, MODES, NOTE_PAPER, SHADOWS,
                                  THEME_BOOT, THEME_KEY, ACCENT_KEY, chart_colors, palette,
                                  resolve, theme_css)
from mail_assistant.webui import THEME, theme_script

SOURCE = Path(webui.__file__).read_text(encoding='utf-8')
THEMES = [(mode, accent) for mode in ('light', 'dark') for accent in ACCENTS]


def luminance(tone):
    channels = []
    for index in (1, 3, 5):
        channel = int(tone[index:index + 2], 16) / 255
        channels.append(channel / 12.92 if channel <= 0.04045
                        else ((channel + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one, two):
    light, dark = sorted((luminance(one), luminance(two)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


class PaletteTests(unittest.TestCase):
    def test_both_themes_name_the_same_tokens(self):
        self.assertEqual(set(LIGHT), set(DARK))
        self.assertEqual(set(SHADOWS['light']), set(SHADOWS['dark']))
        for key, (name, light, dark) in ACCENTS.items():
            with self.subTest(key):
                self.assertTrue(name)
                self.assertEqual(set(light), set(dark))
                self.assertEqual(set(light), set(ACCENTS['blue'][1]))

    def test_every_value_is_a_hex(self):
        for mode, accent in THEMES:
            for key, value in palette(mode, accent).items():
                self.assertRegex(value, r'^#[0-9A-Fa-f]{6}$', f'{mode}/{accent} {key}')

    def test_every_token_a_page_names_is_answered(self):
        """A var(--x) nobody defines is a colour that silently falls back to nothing."""
        named = set(re.findall(r"var\(--([a-z0-9-]+)\)", THEME + SOURCE))
        named |= set(re.findall(r"var\('([a-z0-9-]+)'\)", SOURCE))
        named |= {f'note-{key}' for key in NOTE_PAPER} | {f'note-{key}-edge' for key in NOTE_PAPER}
        static = set(re.findall(r'--([a-z0-9-]+):', THEME))
        for mode, accent in THEMES:
            answered = set(palette(mode, accent)) | set(SHADOWS[mode]) | static
            self.assertEqual(named - answered, set(), f'{mode}/{accent}')

    def test_light_blue_is_the_palette_the_app_always_drew(self):
        """Nobody who never opens 화면 should see a single pixel move."""
        values = palette('light', 'blue')
        self.assertEqual(values['brand'], '#3182F6')
        self.assertEqual(values['ink'], '#141F2C')
        self.assertEqual(values['card'], '#FFFFFF')
        self.assertEqual(resolve('var(--brand-soft)'), '#E8F3FF')


class ReadingTests(unittest.TestCase):
    """The text has to read on the card it sits on, in every theme."""

    def test_text_reads_on_the_card_and_the_ground(self):
        for mode in ('light', 'dark'):
            values = palette(mode)
            for ground in ('card', 'bg', 'sunken'):
                with self.subTest(mode=mode, ground=ground):
                    self.assertGreaterEqual(contrast(values['ink'], values[ground]), 7)
                    self.assertGreaterEqual(contrast(values['subtle'], values[ground]), 4.5)

    def test_a_side_note_reads_on_the_card(self):
        """muted is TDS grey-500 in the light: 3:1 on the card is its floor, and the dark
        theme is held to the same."""
        for mode in ('light', 'dark'):
            values = palette(mode)
            self.assertGreaterEqual(contrast(values['muted'], values['card']), 3, mode)

    def test_status_hues_read_on_the_dark_card(self):
        """TDS green-500 is 1.6:1 on a dark card; the dark theme lifts all three."""
        values = palette('dark')
        for key in ('urgent', 'soon', 'ok'):
            self.assertGreaterEqual(contrast(values[key], values['card']), 4.5, key)

    def test_a_white_label_reads_on_every_brand_fill(self):
        """시작, 저장, the live toggle — white on brand is the one pairing every theme has."""
        for mode, accent in THEMES:
            brand = palette(mode, accent)['brand']
            self.assertGreaterEqual(contrast('#FFFFFF', brand), 3, f'{mode}/{accent} {brand}')

    def test_the_brand_reads_as_text_on_the_card(self):
        """A link and a live nav row are brand text on the card."""
        for mode, accent in THEMES:
            values = palette(mode, accent)
            self.assertGreaterEqual(contrast(values['brand'], values['card']), 3,
                                    f'{mode}/{accent}')

    def test_the_toast_is_dark_in_both_themes(self):
        """Its text and icons are written once, in white and pastels."""
        for mode in ('light', 'dark'):
            self.assertGreaterEqual(contrast('#FFFFFF', palette(mode)['inverse']), 7, mode)

    def test_the_trend_ramp_grows_towards_the_strong_end(self):
        """Light: faint is light and strong is dark. Dark: the other way round."""
        for mode, accent in THEMES:
            values = palette(mode, accent)
            steps = [contrast(values[f'trend-{n}'], values['card']) for n in (1, 2, 3)]
            self.assertEqual(steps, sorted(steps), f'{mode}/{accent} {steps}')

    def test_memo_paper_carries_the_text(self):
        for mode in ('light', 'dark'):
            values = palette(mode)
            for key in NOTE_PAPER:
                self.assertGreaterEqual(contrast(values['ink'], values[f'note-{key}']), 7,
                                        f'{mode} {key}')


class CssTests(unittest.TestCase):
    def test_light_is_root_and_the_rest_are_classes(self):
        css = theme_css()
        self.assertTrue(css.startswith(':root {'))
        self.assertIn('html.ma-dark {', css)
        # A dark pink needs both selectors and must come after either alone.
        self.assertLess(css.index('html[data-accent="pink"]'),
                        css.index('html.ma-dark[data-accent="pink"]'))
        self.assertLess(css.index('html.ma-dark {'), css.index('html.ma-dark[data-accent'))
        self.assertNotIn('data-accent="blue"', css)

    def test_theme_carries_the_blocks_once(self):
        self.assertEqual(THEME.count('html.ma-dark {'), 1)

    def test_no_hex_is_left_in_a_theme_rule(self):
        """Outside the token blocks, white on brand and the toast's pastels are all."""
        body = THEME.split(theme_css(), 1)[1]
        allowed = {'#fff', '#000', '#a1a1aa', '#fca5a5', '#fcd34d', '#93b8ff', '#d4d4d8'}
        found = {tone.lower() for tone in re.findall(r'#[0-9a-fA-F]{3,6}\b', body)}
        self.assertLessEqual(found, allowed)


class BootTests(unittest.TestCase):
    def test_the_boot_reads_both_keys_and_follows_the_system(self):
        self.assertIn(THEME_KEY, THEME_BOOT)
        self.assertIn(ACCENT_KEY, THEME_BOOT)
        self.assertIn('prefers-color-scheme: dark', THEME_BOOT)
        self.assertIn('Quasar.Dark.set', THEME_BOOT)
        self.assertIn('window.maPaint', THEME_BOOT)

    def test_a_choice_is_written_through_json(self):
        self.assertEqual(theme_script(THEME_KEY, 'dark'), 'maSetTheme("ma-theme", "dark")')
        self.assertIn('\\"', theme_script(THEME_KEY, '"); alert(1); ("'))

    def test_the_modes_are_the_three_the_boot_knows(self):
        self.assertEqual([key for key, _ in MODES], ['light', 'dark', 'system'])
        for key, _ in MODES[:2]:
            self.assertIn(f"'{key}'", THEME_BOOT.replace('"', "'"))


class ChartTests(unittest.TestCase):
    def test_a_token_in_an_option_is_resolved_by_the_browser(self):
        option = {'color': 'var(--brand)', 'series': [{'itemStyle': {'color': '#123456'}},
                                                     {'label': {'color': 'var(--ink)'}}],
                  'width': 2}
        shaped = chart_colors(option)
        self.assertEqual(shaped[':color'], 'maPaint("var(--brand)")')
        self.assertNotIn('color', shaped)
        self.assertEqual(shaped['series'][0]['itemStyle']['color'], '#123456')
        self.assertEqual(shaped['series'][1]['label'][':color'], 'maPaint("var(--ink)")')
        self.assertEqual(shaped['width'], 2)
        self.assertEqual(option['color'], 'var(--brand)')      # copied, not mutated

    def test_the_real_charts_carry_no_unresolved_token(self):
        for option in (webui.bar_option([('긴급', 1), ('높음', 0)], webui.STATUS),
                       webui.trend_option([('2026-12-14', {'collected': 1, 'analyzed': 1,
                                                           'exported': 0})])):
            text = repr(chart_colors(option))
            for found in re.finditer(r"'(\w+)': 'var\(", text):
                self.fail(f'{found.group(1)} still holds a raw token')


if __name__ == '__main__':
    unittest.main()
