import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, type HeadConfig } from 'vitepress'

const siteName = 'pbi-agent'
const siteDescription =
  'Local coding agent for skills, commands, agents, and multi-domain workflows'
const siteBase = '/pbi-agent/'
const siteUrl = 'https://pbi-agent.github.io/pbi-agent/'
const socialImageUrl = new URL('social-card.jpg', siteUrl).toString()
const faviconUrl = '/logo.jpg'
const docsDir = path.dirname(fileURLToPath(import.meta.url))
const sharedPublicDir = path.resolve(docsDir, '../../src/pbi_agent/web/static')

function resolvePageUrl(page: string): string {
  if (page === 'index.md') {
    return siteUrl
  }

  const path = page.endsWith('/index.md')
    ? page.slice(0, -'index.md'.length)
    : page.replace(/\.md$/, '')

  return new URL(path, siteUrl).toString()
}

function resolveSocialTitle(title: string, page: string): string {
  if (page === 'index.md') {
    return 'pbi-agent docs'
  }

  return `${title} | pbi-agent docs`
}

function buildSocialHead(
  page: string,
  title: string,
  description: string
): HeadConfig[] {
  const metaTitle = resolveSocialTitle(title || siteName, page)
  const metaDescription = description || siteDescription
  const pageUrl = resolvePageUrl(page)

  return [
    ['link', { rel: 'canonical', href: pageUrl }],
    ['meta', { property: 'og:type', content: 'website' }],
    ['meta', { property: 'og:site_name', content: siteName }],
    ['meta', { property: 'og:title', content: metaTitle }],
    ['meta', { property: 'og:description', content: metaDescription }],
    ['meta', { property: 'og:url', content: pageUrl }],
    ['meta', { property: 'og:image', content: socialImageUrl }],
    [
      'meta',
      { property: 'og:image:alt', content: 'pbi-agent documentation preview' }
    ],
    ['meta', { name: 'twitter:card', content: 'summary_large_image' }],
    ['meta', { name: 'twitter:title', content: metaTitle }],
    ['meta', { name: 'twitter:description', content: metaDescription }],
    ['meta', { name: 'twitter:image', content: socialImageUrl }]
  ]
}

export default defineConfig({
  title: siteName,
  titleTemplate: ':title | pbi-agent',
  description: siteDescription,
  lang: 'en-US',
  base: siteBase,
  cleanUrls: true,
  lastUpdated: true,
  srcExclude: ['**/README.md'],
  head: [
    ['link', { rel: 'icon', type: 'image/jpeg', href: faviconUrl }],
    ['link', { rel: 'apple-touch-icon', href: faviconUrl }],
    ['meta', { name: 'theme-color', content: '#0f172a' }]
  ],
  markdown: {
    image: {
      lazyLoading: true
    }
  },
  vite: {
    publicDir: sharedPublicDir
  },
  transformHead(context) {
    return buildSocialHead(
      context.page,
      context.pageData.title,
      context.description
    )
  },
  themeConfig: {
    nav: [
      { text: 'Docs', link: '/introduction', activeMatch: '^/(introduction|installation|providers|web-ui|speech-to-text|session-commands|cli|sandbox|kanban-dashboard|scheduled-tasks|model-profiles|computer-use|customization|tools|extensions|environment|changelog)' },
      { text: 'Changelog', link: '/changelog/' },
      { text: 'GitHub', link: 'https://github.com/pbi-agent/pbi-agent' }
    ],
    sidebar: [
      {
        text: 'Getting Started',
        collapsed: false,
        items: [
          { text: 'Introduction', link: '/introduction' },
          { text: 'Installation', link: '/installation' },
          { text: 'Providers', link: '/providers' }
        ]
      },
      {
        text: 'Using pbi-agent',
        collapsed: false,
        items: [
          { text: 'Web UI', link: '/web-ui' },
          { text: 'Speech-to-text', link: '/speech-to-text' },
          { text: 'Session Commands', link: '/session-commands' },
          { text: 'CLI', link: '/cli' },
          { text: 'Docker Sandbox', link: '/sandbox' },
          { text: 'Kanban Dashboard', link: '/kanban-dashboard' },
          { text: 'Scheduled Tasks', link: '/scheduled-tasks' },
          { text: 'Model Profiles', link: '/model-profiles' },
          { text: 'Computer Use', link: '/computer-use' }
        ]
      },
      {
        text: 'Customizing',
        collapsed: false,
        items: [
          {
            text: 'Customization',
            link: '/customization/',
            items: [
              { text: 'Custom System Prompt', link: '/customization/instructions' },
              { text: 'Project Rules', link: '/customization/project-rules' },
              { text: 'Project Skills', link: '/customization/skills' },
              { text: 'Project Commands', link: '/customization/commands' },
              { text: 'Project Sub-agents', link: '/customization/sub-agents' },
              { text: 'Hooks', link: '/customization/hooks' },
              { text: 'Workspace Reload', link: '/customization/reload' },
              { text: 'MCP Servers', link: '/customization/mcp' },
              { text: 'Kits', link: '/customization/kits' },
              { text: 'File Constraints', link: '/customization/file-constraints' }
            ]
          },
          { text: 'Built-in Tools', link: '/tools' },
          { text: 'Browser Control', link: '/browser-use' },
          { text: 'Python Extensions', link: '/extensions' },
          { text: 'Environment Variables', link: '/environment' }
        ]
      },
      {
        text: 'Release Notes',
        collapsed: false,
        items: [
        { text: 'Changelog', link: '/changelog/' },
        { text: 'v0.90.0', link: '/changelog/v0.90.0' },
        { text: 'v0.89.0', link: '/changelog/v0.89.0' },
        { text: 'v0.88.0', link: '/changelog/v0.88.0' },
        { text: 'v0.87.0', link: '/changelog/v0.87.0' },
        { text: 'v0.86.0', link: '/changelog/v0.86.0' },
        { text: 'v0.85.0', link: '/changelog/v0.85.0' },
        { text: 'v0.84.0', link: '/changelog/v0.84.0' },
        { text: 'v0.83.0', link: '/changelog/v0.83.0' },
        { text: 'v0.82.0', link: '/changelog/v0.82.0' },
        { text: 'v0.81.0', link: '/changelog/v0.81.0' },
        { text: 'v0.80.0', link: '/changelog/v0.80.0' },
        { text: 'v0.79.0', link: '/changelog/v0.79.0' },
        { text: 'v0.78.0', link: '/changelog/v0.78.0' },
        { text: 'v0.77.0', link: '/changelog/v0.77.0' },
        { text: 'v0.76.0', link: '/changelog/v0.76.0' },
        { text: 'v0.75.0', link: '/changelog/v0.75.0' },
        { text: 'v0.74.0', link: '/changelog/v0.74.0' },
        { text: 'v0.73.0', link: '/changelog/v0.73.0' },
        { text: 'v0.72.0', link: '/changelog/v0.72.0' },
        { text: 'v0.71.0', link: '/changelog/v0.71.0' },
        { text: 'v0.70.0', link: '/changelog/v0.70.0' },
        { text: 'v0.69.0', link: '/changelog/v0.69.0' },
        { text: 'v0.68.0', link: '/changelog/v0.68.0' },
        { text: 'v0.67.0', link: '/changelog/v0.67.0' },
        { text: 'v0.66.0', link: '/changelog/v0.66.0' },
        { text: 'v0.65.0', link: '/changelog/v0.65.0' },
        { text: 'v0.64.0', link: '/changelog/v0.64.0' },
        { text: 'v0.63.0', link: '/changelog/v0.63.0' },
        { text: 'v0.62.0', link: '/changelog/v0.62.0' },
        { text: 'v0.61.0', link: '/changelog/v0.61.0' },
        { text: 'v0.60.0', link: '/changelog/v0.60.0' },
        { text: 'v0.59.0', link: '/changelog/v0.59.0' },
        { text: 'v0.58.0', link: '/changelog/v0.58.0' },
        { text: 'v0.57.0', link: '/changelog/v0.57.0' },
        { text: 'v0.56.0', link: '/changelog/v0.56.0' },
        { text: 'v0.55.0', link: '/changelog/v0.55.0' },
        { text: 'v0.54.0', link: '/changelog/v0.54.0' },
        { text: 'v0.53.0', link: '/changelog/v0.53.0' },
        { text: 'v0.52.0', link: '/changelog/v0.52.0' },
        { text: 'v0.51.0', link: '/changelog/v0.51.0' },
        { text: 'v0.50.0', link: '/changelog/v0.50.0' },
        { text: 'v0.49.0', link: '/changelog/v0.49.0' },
        { text: 'v0.48.0', link: '/changelog/v0.48.0' },
        { text: 'v0.47.0', link: '/changelog/v0.47.0' },
        { text: 'v0.46.0', link: '/changelog/v0.46.0' },
        { text: 'v0.45.0', link: '/changelog/v0.45.0' },
        { text: 'v0.44.0', link: '/changelog/v0.44.0' },
        { text: 'v0.43.0', link: '/changelog/v0.43.0' },
        { text: 'v0.42.0', link: '/changelog/v0.42.0' },
        { text: 'v0.41.0', link: '/changelog/v0.41.0' },
        { text: 'v0.40.0', link: '/changelog/v0.40.0' },
        { text: 'v0.39.0', link: '/changelog/v0.39.0' },
        { text: 'v0.38.0', link: '/changelog/v0.38.0' },
        { text: 'v0.37.0', link: '/changelog/v0.37.0' },
        { text: 'v0.36.0', link: '/changelog/v0.36.0' },
        { text: 'v0.35.0', link: '/changelog/v0.35.0' },
        { text: 'v0.34.0', link: '/changelog/v0.34.0' },
        { text: 'v0.33.0', link: '/changelog/v0.33.0' },
        { text: 'v0.32.0', link: '/changelog/v0.32.0' },
        { text: 'v0.31.0', link: '/changelog/v0.31.0' },
        { text: 'v0.30.0', link: '/changelog/v0.30.0' },
        { text: 'v0.29.0', link: '/changelog/v0.29.0' },
        { text: 'v0.28.0', link: '/changelog/v0.28.0' },
        { text: 'v0.27.0', link: '/changelog/v0.27.0' },
        { text: 'v0.26.0', link: '/changelog/v0.26.0' },
        { text: 'v0.25.0', link: '/changelog/v0.25.0' },
        { text: 'v0.24.0', link: '/changelog/v0.24.0' },
        { text: 'v0.23.0', link: '/changelog/v0.23.0' },
        { text: 'v0.22.0', link: '/changelog/v0.22.0' },
        { text: 'v0.21.0', link: '/changelog/v0.21.0' },
          { text: 'v0.20.0', link: '/changelog/v0.20.0' },
          { text: 'v0.19.0', link: '/changelog/v0.19.0' },
          { text: 'v0.18.0', link: '/changelog/v0.18.0' },
          { text: 'v0.17.0', link: '/changelog/v0.17.0' },
          { text: 'v0.16.0', link: '/changelog/v0.16.0' },
          { text: 'v0.15.0', link: '/changelog/v0.15.0' },
          { text: 'v0.14.0', link: '/changelog/v0.14.0' },
          { text: 'v0.13.0', link: '/changelog/v0.13.0' },
          { text: 'v0.12.2', link: '/changelog/v0.12.2' },
          { text: 'v0.12.1', link: '/changelog/v0.12.1' },
          { text: 'v0.12.0', link: '/changelog/v0.12.0' },
          { text: 'v0.11.0', link: '/changelog/v0.11.0' },
          { text: 'v0.10.0', link: '/changelog/v0.10.0' },
          { text: 'v0.9.2', link: '/changelog/v0.9.2' },
          { text: 'v0.9.1', link: '/changelog/v0.9.1' },
          { text: 'v0.9.0', link: '/changelog/v0.9.0' },
          { text: 'v0.8.0', link: '/changelog/v0.8.0' },
          { text: 'v0.7.0', link: '/changelog/v0.7.0' },
          { text: 'v0.6.0', link: '/changelog/v0.6.0' },
          { text: 'v0.5.0', link: '/changelog/v0.5.0' },
          { text: 'v0.4.0', link: '/changelog/v0.4.0' },
          { text: 'v0.3.1', link: '/changelog/v0.3.1' },
          { text: 'v0.3.0', link: '/changelog/v0.3.0' },
          { text: 'v0.2.0', link: '/changelog/v0.2.0' },
          { text: 'v0.1.0', link: '/changelog/v0.1.0' },
          { text: 'v0.0.33', link: '/changelog/v0.0.33' }
        ]
      }
    ],
    outline: { level: [2, 3], label: 'On this page' },
    search: {
      provider: 'local'
    },
    externalLinkIcon: true,
    editLink: {
      pattern:
        'https://github.com/pbi-agent/pbi-agent/edit/master/docs/:path',
      text: 'Edit this page on GitHub'
    },
    socialLinks: [
      { icon: 'github', link: 'https://github.com/pbi-agent/pbi-agent' }
    ],
    footer: {
      message: 'Released under the MIT License.',
      copyright: 'Copyright © 2026 pbi-agent contributors'
    }
  }
})
