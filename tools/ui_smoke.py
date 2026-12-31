import secrets
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

env_path = Path(__file__).resolve().parents[1] / ".env"
config = dict(
    line.split("=", 1) for line in env_path.read_text().splitlines() if "=" in line
)
if config.get("LOGVISION_MODE") != "demo" or sys.argv[1:] != ["--disposable-demo"]:
    raise SystemExit("Use --disposable-demo only on an isolated Demo installation.")
port = int(config["WEB_PORT"])
base = f"http://127.0.0.1:{port}"

with sync_playwright() as pw:
    b = pw.chromium.launch(
        channel="msedge" if sys.platform == "win32" else "chrome",
        headless=True,
        args=["--enable-unsafe-swiftshader"],
    )
    p = b.new_page(viewport=dict(width=1440, height=960))
    p.set_default_timeout(35000)
    errs = []
    p.on("pageerror", lambda e: errs.append(str(e)))

    mode = p.request.get(base + "/api/v1/auth/setup")
    if mode.status != 404:
        raise SystemExit("Refusing Live installation")
    r = p.request.post(
        base + "/api/v1/auth/register",
        headers={"X-LogVision": "1"},
        data=dict(
            username="qa_" + secrets.token_hex(5), password=secrets.token_urlsafe(24)
        ),
    )
    assert r.ok, r.status
    p.goto(base)
    p.locator(".critical-link").wait_for()
    p.locator(".incident").first.wait_for()
    p.locator("canvas").first.wait_for()
    for family in ("Manrope Variable", "JetBrains Mono"):
        assert p.evaluate(
            """async family => {
                const fonts = await document.fonts.load('400 14px "' + family + '"', 'Сбой 123');
                return fonts.length > 0 && fonts.every(font => font.status === 'loaded');
            }""",
            family,
        ), family
    sky = p.locator(".sky")
    sky.focus()
    for key in ("ArrowRight", "=", "Home"):
        sky.press(key)
    p.get_by_title("Исходная проекция t-SNE без раздвижения сфер").click()
    p.get_by_text("t-SNE · исходная", exact=True).wait_for()
    p.get_by_title("Раздвинуть сферы для чтения").click()
    labels = p.get_by_title("Подписи", exact=True)
    labels.click()
    assert p.locator(".anchor").count() == 0
    labels.click()
    p.locator(".anchor:visible").first.wait_for()
    p.wait_for_function("""() => {
        const labels = [...document.querySelectorAll('.space .anchor')]
            .filter(el => getComputedStyle(el).visibility === 'visible');
        const obstacles = [...document.querySelectorAll('.map-tools, .zoom, .legend')];
        const rects = [...labels, ...obstacles].map(el => el.getBoundingClientRect());
        return labels.length > 0 && labels.every((el, i) => {
            const a = rects[i];
            return rects.slice(i + 1).every(b => a.right <= b.left || a.left >= b.right ||
                a.bottom <= b.top || a.top >= b.bottom);
        });
    }""")
    print(p.locator(".scope").inner_text(), p.locator("canvas").count(), errs)

    p.get_by_text("Кластеры P1", exact=True).click()
    assert all(i == "P1" for i in p.locator(".incident .badge").all_inner_texts())
    p.locator(".critical-link").click()
    p.locator(".log-row").first.wait_for()

    p.keyboard.press("/")
    search = p.get_by_label("Поиск по логам")
    assert search.evaluate("el => el === document.activeElement")
    search.fill("demo")
    p.keyboard.press("Escape")
    assert search.input_value() == ""
    p.locator("button.log-row").first.click()
    p.locator("dialog[open]").wait_for()
    p.keyboard.press("Escape")
    p.locator("dialog[open]").wait_for(state="hidden")
    p.get_by_text("Обзор", exact=True).click()
    p.get_by_role("button", name="Список", exact=True).click()
    p.get_by_label("Порядок кластеров").select_option("count")
    counts = [
        int("".join(v.split()))
        for v in p.locator("button.incident b").all_inner_texts()
    ]
    assert counts and counts == sorted(counts, reverse=True)
    for w in [320, 390, 768, 1366, 1920]:
        p.set_viewport_size(dict(width=w, height=850))
        p.wait_for_timeout(250)
        print(w, p.evaluate("document.documentElement.scrollWidth"))
        assert p.evaluate("document.documentElement.scrollWidth") <= w

    def library():
        p.get_by_text("Аналитика", exact=True).first.click()
        p.get_by_text("Конструктор графиков", exact=True).click()
        with p.expect_response("**/dashboards/templates/me") as result:
            p.get_by_label("Хранилище шаблонов").select_option("profile")
        assert result.value.ok, result.value.status

    library()
    p.get_by_label("Название графика").fill("Test Profile")
    p.get_by_text("Сохранить шаблон", exact=True).click()
    p.get_by_text("Сохранено в «Мои графики»", exact=True).wait_for()
    p.reload()
    library()
    p.get_by_label("Шаблоны графиков").select_option(label="Test Profile")
    p.get_by_text("Удалить шаблон", exact=True).click()
    p.get_by_text("Шаблон удалён", exact=True).wait_for()
    print("profile save/reload/delete OK")

    def click(label):
        p.get_by_text(label, exact=True).first.click()

    click("Обзор")
    p.locator("button.incident").first.click()
    click("Создать инцидент")
    row = p.locator(".case-list article").first
    row.get_by_text("Взять в работу", exact=True).click()
    row.get_by_label("Заметка команды").fill("Проверили token=private")
    row.get_by_text("Завершить", exact=True).click()
    row.get_by_text("Проверили token=[hidden]", exact=True).wait_for()
    p.reload()
    click("История")
    case = (
        p.locator(".case-list article")
        .filter(has_text="Проверили token=[hidden]")
        .first
    )
    case.get_by_text("Открыть снимок", exact=True).click()
    p.get_by_text("Вернуться к потоку", exact=True).first.wait_for()
    p.get_by_text("Создать инцидент", exact=True).wait_for()
    print("incident workflow + persisted snapshot OK")
    assert not errs, errs
    b.close()
