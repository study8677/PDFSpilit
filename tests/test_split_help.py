from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import unittest


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids[attrs['id']] += 1
        if tag == 'input' and 'name' in attrs:
            self.fields[attrs['name']] = attrs


class SplitHelpTest(unittest.TestCase):
    def test_help_references_are_unique_and_match_fields(self):
        template = Path(__file__).resolve().parents[1] / 'pdfSplit/templates/split_options.html'
        parser = Elements()
        parser.feed(template.read_text(encoding='utf-8'))
        for field, help_id in [('page_ranges', 'page-ranges-help'), ('interval', 'interval-help')]:
            self.assertEqual(parser.fields[field].get('aria-describedby'), help_id)
            self.assertEqual(parser.ids[help_id], 1)


if __name__ == '__main__':
    unittest.main()
