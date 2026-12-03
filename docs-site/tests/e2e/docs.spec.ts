import { expect, test } from '@playwright/test'
import { DocsPage } from './pages/DocsPage'

test.describe('PyMC Marketing MCP Documentation Site', () => {
  test('renders home page with Clean Slate theme and zero runtime errors', async ({ page }) => {
    const consoleErrors: string[] = []
    const pageErrors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => pageErrors.push(err.message))

    const docs = new DocsPage(page)
    await docs.gotoHome()

    await expect(docs.mainHeading).toContainText('PyMC Marketing MCP')

    // Verify 21st.dev Clean Slate CSS custom properties are active
    const bgToken = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue('--background').trim(),
    )
    expect(bgToken).toBe('#f8fafc')

    // Toggle dark mode and verify dark theme token activates
    await docs.themeToggle.click()
    await expect(page.locator('html')).toHaveClass(/dark/)
    const darkBgToken = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue('--background').trim(),
    )
    expect(darkBgToken).toBe('#0f172a')

    expect(consoleErrors).toEqual([])
    expect(pageErrors).toEqual([])
  })

  test('navigates all sidebar pages with valid HTTP 200 and headings', async ({ page, request }) => {
    const docs = new DocsPage(page)
    await docs.gotoHome()

    const hrefs = await docs.sidebarLinks.evaluateAll((els) =>
      els.map((el) => (el as HTMLAnchorElement).href).filter(Boolean),
    )
    expect(hrefs.length).toBe(20)

    for (const url of hrefs) {
      const res = await request.get(url)
      expect(res.status(), `Expected 200 for ${url}`).toBe(200)
    }

    // Spot-navigate through key pages via UI
    await page.locator('.VPSidebar a.link', { hasText: 'Decision Safety & Gates' }).click()
    await expect(docs.mainHeading).toContainText(/Decision safety/i)

    await page.locator('.VPSidebar a.link', { hasText: 'Tools Reference' }).click()
    await expect(docs.mainHeading).toContainText(/Tools reference/i)
    await expect(page.locator('main table').first()).toBeVisible()
  })

  test('local search locates diagnose_mmm and opens the target page', async ({ page }) => {
    const docs = new DocsPage(page)
    await docs.gotoHome()

    await docs.searchAndOpen('diagnose_mmm', /Decision safety|MMM end to end|Tools reference/i)
    await expect(docs.mainHeading).toBeVisible()
    await expect(page.locator('main')).toContainText('diagnose_mmm')
  })

  test('mobile viewport has no horizontal overflow and opens navigation drawer', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    const docs = new DocsPage(page)
    await docs.gotoHome()

    const hasHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    )
    expect(hasHorizontalOverflow).toBe(false)

    const menuButton = page.locator('button.VPLocalNavOutlineDropdown, button[aria-label*="Menu" i], button.VPNavBarHamburger').first()
    await expect(menuButton).toBeVisible()
  })
})
