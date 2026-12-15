"""Every page of the website renders and links only to pages that exist."""
import re

from figstat import catalog, site


def test_every_page_renders_and_internal_links_resolve():
    for name in site.PAGES:
        text = site.page(name)
        assert "<h1" in text and "FigStat" in text
        for target in re.findall(r'href="/site/([^"#]*)"', text):
            assert (target or "index") in site.PAGES, (name, target)


def test_reference_pages_list_everything_the_program_offers():
    listing = catalog.listing()
    analyses, graphs = site.page("analyses"), site.page("graphs")
    assert all(a["label"].replace("'", "&#x27;") in analyses for a in listing["analyses"])
    assert all(g["label"].replace("'", "&#x27;") in graphs for g in listing["graphs"])
