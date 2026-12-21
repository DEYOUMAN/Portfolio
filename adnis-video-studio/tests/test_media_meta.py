import httpx
from PIL import Image

from adnis_studio import metadata as meta
from adnis_studio.media import Library, MediaSelector
from adnis_studio.subtitles import build_srt, chunk_text


def _jpeg_bytes():
    import io
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (10, 20, 30)).save(buf, "JPEG")
    return buf.getvalue()


def _pixabay_handler(calls):
    jpg = _jpeg_bytes()

    def handler(req):
        calls.append(str(req.url))
        if req.url.host == "pixabay.com" and req.url.path == "/api/videos/":
            return httpx.Response(200, json={"hits": []})
        if req.url.host == "pixabay.com" and req.url.path == "/api/":
            return httpx.Response(200, json={"hits": [{"id": 42, "largeImageURL": "https://cdn.pixabay.com/x/42.jpg",
                                                       "pageURL": "https://pixabay.com/photos/42", "user": "ann",
                                                       "imageWidth": 64, "imageHeight": 36}]})
        if req.url.host == "cdn.pixabay.com":
            return httpx.Response(200, content=jpg)
        return httpx.Response(404)
    return handler


def test_pixabay_image_fallback_with_provenance_and_cache(settings, ledger, tmp_path):
    settings.pixabay_api_key = "k"
    calls = []
    client = httpx.Client(transport=httpx.MockTransport(_pixabay_handler(calls)))
    sel = MediaSelector(settings, ledger, "j", client=client)
    brand = {"name": "B", "primary": "#000000", "accent": "#ffffff", "text": "#ffffff", "font": ""}
    scene = {"id": "s01", "search_terms": ["resume"], "visual_type": "video", "on_screen_text": "x"}
    a = sel.choose(scene, set(), brand, (320, 180), tmp_path)
    assert a["provider"] == "pixabay" and a["kind"] == "image"
    assert a["author"] == "ann" and a["page_url"].endswith("/42") and "Pixabay" in a["license"]
    n = len(calls)
    # Second scene, same query: search is cached, asset 42 already used -> branded card
    b = sel.choose(dict(scene, id="s02"), {"pixabay-i-42"}, brand, (320, 180), tmp_path)
    assert len(calls) == n
    assert b["provider"] == "generated"


def test_library_has_priority(settings, ledger, tmp_path):
    img = tmp_path / "mine.jpg"
    Image.new("RGB", (64, 36)).save(img)
    Library(settings.library_dir).add(img, ["resume", "desk"], "Owned by ADNIS")
    sel = MediaSelector(settings, ledger, "j")
    brand = {"name": "B", "primary": "#000000", "accent": "#ffffff", "text": "#ffffff", "font": ""}
    a = sel.choose({"id": "s01", "search_terms": ["resume tips"], "visual_type": "video"}, set(), brand,
                   (320, 180), tmp_path)
    assert a["provider"] == "library" and a["license"] == "Owned by ADNIS"


def test_subtitles_monotonic():
    srt = build_srt([{"narration": "One two three. " * 10, "start": 0, "audio_seconds": 8},
                     {"narration": "Next scene here.", "start": 8.5, "audio_seconds": 2}])
    assert srt.startswith("1\n00:00:00,000 --> ")
    assert "00:00:08,500" in srt
    assert all(len(c) <= 84 for c in chunk_text("word " * 100))


def test_chapters_rules():
    scenes = [{"section": "hook"}, {"section": "lesson", "chapter": "Step 1"},
              {"section": "lesson", "chapter": "Step 2"}, {"section": "lesson", "chapter": "Too close"},
              {"section": "cta"}]
    ch = meta.chapters(scenes, [0, 20, 45, 50, 70], "en")
    assert ch[0] == (0.0, "Intro")
    assert [t for _, t in ch] == ["Intro", "Step 1", "Step 2", "Next steps"]
    assert meta.chapters(scenes[:2], [0, 20], "en") == []  # fewer than 3 -> none


def test_wordpress_html_placeholder_then_embed(article, preset):
    sb = {"sources": ["https://example.com/src"]}
    html = meta.wordpress_html(article, sb, preset)
    assert "VIDEO PLACEHOLDER" in html and "<h2>Read the job posting like a recruiter</h2>" in html
    html2 = meta.wordpress_html(article, sb, preset, "https://youtu.be/abc")
    assert "wp:embed" in html2 and "youtu.be/abc" in html2
    assert "affiliate" in html2


def test_slugify():
    assert meta.slugify("Adapter son CV à l'offre !") == "adapter-son-cv-a-l-offre"
