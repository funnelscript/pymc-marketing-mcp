import type { Locator, Page } from '@playwright/test'

export class DocsPage {
  readonly page: Page
  readonly mainHeading: Locator
  readonly searchButton: Locator
  readonly themeToggle: Locator
  readonly sidebarLinks: Locator

  constructor(page: Page) {
    this.page = page
    this.mainHeading = page.locator('main h1').first()
    this.searchButton = page.getByRole('button', { name: /search/i }).first()
    this.themeToggle = page.getByRole('switch').first()
    this.sidebarLinks = page.locator('.VPSidebar a.link')
  }

  async gotoHome(): Promise<void> {
    await this.page.goto('./', { waitUntil: 'networkidle' })
    await this.mainHeading.waitFor({ state: 'visible' })
  }

  async searchAndOpen(query: string, expectedResult: RegExp): Promise<void> {
    await this.searchButton.click()
    const input = this.page.locator('#localsearch-input')
    await input.waitFor({ state: 'visible' })
    await input.fill(query)
    const resultLink = this.page.locator('.VPLocalSearchBox a.result').filter({ hasText: expectedResult }).first()
    await resultLink.waitFor({ state: 'visible' })
    await resultLink.click()
  }
}
