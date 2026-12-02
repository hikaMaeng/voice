// 음성 합성 API 재생기(/player) — 스트리밍 재생·일시 정지·재개·중지를 실제 엔진으로 확인한다. 계약: docs/speech-api.md
// 대상: 배포된 speech-api(npm run speech:deploy). SPEECH_E2E_BASE · SPEECH_E2E_VOICE · SPEECH_E2E_MODEL 로 바꾼다.
import { expect, test, type Page } from "@playwright/test";

const BASE = process.env.SPEECH_E2E_BASE || "http://127.0.0.1:8770";
const VOICE = process.env.SPEECH_E2E_VOICE || "20261102-163649-51a4cc";   // 본인 나레이션(참조 세트)
const MODEL = process.env.SPEECH_E2E_MODEL || "omnivoice";                // 실시간보다 빠른 엔진(재생 중 끊김 없이)
const LONG = Array.from({ length: 30 }, (_, i) => `${i + 1}번째 문장을 천천히 또박또박 읽어 보겠습니다.`).join(" ");

test.use({ baseURL: BASE });

async function setup(page: Page, mode: "mse" | "pcm") {
  await page.goto("/player");
  await expect(page.getByTestId("voice-select").locator(`option[value="${VOICE}"]`)).toHaveCount(1);
  await page.getByTestId("voice-select").selectOption(VOICE);
  await page.getByTestId("model-select").selectOption(MODEL);
  await page.getByTestId("mode-select").selectOption(mode);
  await page.getByTestId("input-text").fill(LONG);
}

const speechId = async (page: Page) => (await page.getByTestId("status").textContent())!.match(/id (\S+)/)![1];

async function meta(page: Page, sid: string) {
  for (let i = 0; i < 120; i++) {
    const r = await page.request.get(`/v1/audio/speech/${sid}`);
    const j = await r.json();
    if (j.status && j.status !== "running") return j;
    await page.waitForTimeout(500);
  }
  throw new Error("meta 가 끝나지 않았다");
}

test("MP3 + MediaSource: 재생 → 일시 정지 → 재개 → 중지(서버가 남은 문장을 멈춘다)", async ({ page }) => {
  expect(await page.evaluate(() => "MediaSource" in window)).toBeTruthy();
  await setup(page, "mse");
  expect(await page.evaluate(() => MediaSource.isTypeSupported("audio/mpeg"))).toBeTruthy();
  await page.getByTestId("play").click();
  await expect(page.getByTestId("status")).toContainText("첫 소리", { timeout: 300_000 });
  const audio = page.getByTestId("audio");
  await expect.poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime), { timeout: 120_000 }).toBeGreaterThan(1.5);

  await page.getByTestId("pause").click();
  await expect(page.locator("body")).toHaveAttribute("data-state", "paused");
  const t1 = await audio.evaluate((a: HTMLAudioElement) => a.currentTime);
  await page.waitForTimeout(1500);
  const t2 = await audio.evaluate((a: HTMLAudioElement) => a.currentTime);
  expect(Math.abs(t2 - t1)).toBeLessThan(0.05);                 // 멈춰 있다
  expect(await audio.evaluate((a: HTMLAudioElement) => a.paused)).toBeTruthy();

  await page.getByTestId("resume").click();
  await expect.poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime), { timeout: 30_000 }).toBeGreaterThan(t2 + 1);

  const sid = await speechId(page);
  await page.getByTestId("stop").click();
  await expect(page.locator("body")).toHaveAttribute("data-state", "idle");
  expect(await audio.evaluate((a: HTMLAudioElement) => a.getAttribute("src"))).toBeNull();
  const m = await meta(page, sid);
  expect(m.status).toBe("stopped");                               // 연결을 끊으면 남은 문장을 만들지 않는다
  expect(m.parts.length).toBeLessThan(m.pieces.length);
});

test("PCM + Web Audio: 재생 → 일시 정지(AudioContext suspend) → 재개 → 중지", async ({ page }) => {
  await setup(page, "pcm");
  await page.getByTestId("play").click();
  await expect(page.getByTestId("status")).toContainText("첫 소리", { timeout: 300_000 });
  await expect.poll(() => page.evaluate(() => (globalThis as any).speechPlayer.ctx?.currentTime ?? 0), { timeout: 60_000 }).toBeGreaterThan(1);

  await page.getByTestId("pause").click();
  await expect.poll(() => page.evaluate(() => (globalThis as any).speechPlayer.ctx?.state)).toBe("suspended");
  const c1 = await page.evaluate(() => (globalThis as any).speechPlayer.ctx.currentTime);
  await page.waitForTimeout(1000);
  expect(await page.evaluate(() => (globalThis as any).speechPlayer.ctx.currentTime)).toBeCloseTo(c1, 1);

  await page.getByTestId("resume").click();
  await expect.poll(() => page.evaluate(() => (globalThis as any).speechPlayer.ctx?.state)).toBe("running");

  const sid = await speechId(page);
  await page.getByTestId("stop").click();
  await expect(page.locator("body")).toHaveAttribute("data-state", "idle");
  const m = await meta(page, sid);
  expect(m.status).toBe("stopped");
});

test("API: 목소리 목록 · 모델 목록 · OpenAI 형식", async ({ request }) => {
  const v = await (await request.get("/v1/audio/voices")).json();
  expect(v.object).toBe("list");
  expect(v.data.find((x: any) => x.id === VOICE)?.object).toBe("audio.voice");
  const m = await (await request.get("/v1/models")).json();
  expect(m.data.find((x: any) => x.id === MODEL)?.env_installed).toBeTruthy();
});
