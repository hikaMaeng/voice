import { expect, test, type Page } from "@playwright/test";

// Codex 데스크톱 다크 모드 일치 시험 — 기대값은 2026-12-03 사용자 스크린샷에서 읽은 픽셀(docs/ui-contract.md 「디자인 토큰」).
// 화면 셸(사이드바 | 본문)의 계약(nav-<route>, aria-current, page-<route>, active-job-count)도 함께 본다.
// 실행: VOICE_E2E_BASE=http://127.0.0.1:8775 npx playwright test tests/e2e/codex-theme.spec.ts
// 재생기: SPEECH_E2E_BASE(기본 http://127.0.0.1:8770)

const CODEX = {
  appBg: "rgb(28, 28, 28)", // #1c1c1c 사이드바
  bg: "rgb(24, 24, 24)", // #181818 본문
  divider: "rgb(33, 33, 33)", // #212121 경계선
  raised: "rgb(46, 46, 46)", // #2e2e2e 선택 항목
  inputBg: "rgb(52, 52, 52)", // #343434 작성창
  inputBorder: "rgb(56, 56, 56)", // #383838
  text: "rgb(243, 243, 243)", // #f3f3f3
  textStrong: "rgb(255, 255, 255)",
  textSide: "rgb(209, 209, 209)", // #d1d1d1
  muted: "rgb(139, 139, 139)", // #8b8b8b
  primaryBg: "rgb(255, 255, 255)", // 보내기 버튼
  primaryText: "rgb(0, 0, 0)",
};
const ROUTES = ["models", "tts", "results", "asr", "jobs", "settings"] as const;
const SHOTS = "tests/e2e/.artifacts/theme";

const css = (page: Page, sel: string, props: string[]) =>
  page.locator(sel).first().evaluate((el, ps) => {
    const s = getComputedStyle(el);
    return Object.fromEntries(ps.map((p) => [p, s.getPropertyValue(p)]));
  }, props);

test.describe("웹 셸과 토큰", () => {
  test.use({ viewport: { width: 1452, height: 1000 } });

  test("사이드바 · 본문 · 경계선 색이 Codex 와 같다", async ({ page }) => {
    await page.goto("/#/tts");
    await expect(page.getByTestId("page-tts")).toBeVisible();
    expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(CODEX.bg);
    const side = await css(page, "aside.sidebar", ["background-color", "border-right-color", "border-right-width"]);
    expect(side["background-color"]).toBe(CODEX.appBg);
    expect(side["border-right-color"]).toBe(CODEX.divider);
    expect(side["border-right-width"]).toBe("1px");
    expect((await css(page, "main", ["background-color"]))["background-color"]).toBe(CODEX.bg);
    expect((await css(page, "main", ["color"]))["color"]).toBe(CODEX.text);
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe("dark");
  });

  test("사이드바 항목: 보통 #d1d1d1, 현재 화면은 #2e2e2e 바탕 · 흰 글자", async ({ page }) => {
    await page.goto("/#/tts");
    const nav = page.getByRole("navigation", { name: "주 메뉴" });
    await expect(nav).toBeVisible();
    const cur = await css(page, '[data-testid="nav-tts"]', ["background-color", "color", "border-top-left-radius"]);
    expect(cur["background-color"]).toBe(CODEX.raised);
    expect(cur["color"]).toBe(CODEX.textStrong);
    expect(cur["border-top-left-radius"]).toBe("8px");
    const other = await css(page, '[data-testid="nav-models"]', ["background-color", "color"]);
    expect(other["background-color"]).toBe("rgba(0, 0, 0, 0)");
    expect(other["color"]).toBe(CODEX.textSide);
    expect((await css(page, '[data-testid="active-job-count"]', ["color"]))["color"]).toBe(CODEX.muted);
  });

  test("입력창은 작성창 색, 주 버튼은 보내기 버튼 색", async ({ page }) => {
    await page.goto("/#/tts");
    await expect(page.getByTestId("page-tts")).toBeVisible();
    const input = await css(page, "main textarea, main input[type=text], main select", ["background-color", "border-top-color", "color"]);
    expect(input["background-color"]).toBe(CODEX.inputBg);
    expect(input["border-top-color"]).toBe(CODEX.inputBorder);
    expect(input["color"]).toBe(CODEX.text);
    const primary = page.locator("main button.primary").first();
    await expect(primary).toBeAttached();
    const p = await primary.evaluate((el) => {
      const s = getComputedStyle(el);
      return { bg: s.backgroundColor, fg: s.color };
    });
    expect(p.bg).toBe(CODEX.primaryBg);
    expect(p.fg).toBe(CODEX.primaryText);
  });

  for (const r of ROUTES) {
    test(`화면 ${r}: 셸 계약과 스크린샷`, async ({ page }) => {
      await page.goto(`/#/${r}`);
      await expect(page.getByTestId(`page-${r}`)).toBeVisible();
      await expect(page.getByTestId(`nav-${r}`)).toHaveAttribute("aria-current", "page");
      await expect(page.locator("h1#page-title")).toBeVisible();
      await expect(page.getByTestId("active-job-count")).toHaveAttribute("data-count", /\d+/);
      // 카탈로그가 필요한 화면은 다 그려진 뒤 찍는다
      await expect(page.getByTestId("catalog-pending")).toHaveCount(0, { timeout: 120_000 });
      await page.screenshot({ path: `${SHOTS}/${r}.png`, fullPage: false });
    });
  }

  test("좁은 화면(390px)에서 사이드바가 위 띠로 접히고 가로 스크롤이 없다", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/#/tts");
    await expect(page.getByTestId("page-tts")).toBeVisible();
    const box = await page.locator("aside.sidebar").boundingBox();
    expect(box!.width).toBeGreaterThan(380);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({ path: `${SHOTS}/tts-390.png` });
  });
});

test("재생기(/player)도 같은 토큰", async ({ page }) => {
  const base = process.env.SPEECH_E2E_BASE || "http://127.0.0.1:8770";
  await page.setViewportSize({ width: 1000, height: 1000 });
  await page.goto(`${base}/player`);
  await expect(page.getByRole("heading", { name: "음성 합성 스트리밍 재생기" })).toBeVisible();
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(CODEX.bg);
  const sec = await css(page, "section", ["background-color"]);
  expect(sec["background-color"]).toBe(CODEX.appBg);
  const ta = await css(page, '[data-testid="input-text"]', ["background-color", "border-top-color"]);
  expect(ta["background-color"]).toBe(CODEX.inputBg);
  expect(ta["border-top-color"]).toBe(CODEX.inputBorder);
  const play = await css(page, '[data-testid="play"]', ["background-color", "color"]);
  expect(play["background-color"]).toBe(CODEX.primaryBg);
  expect(play["color"]).toBe(CODEX.primaryText);
  await page.screenshot({ path: `${SHOTS}/player.png`, fullPage: true });
});
