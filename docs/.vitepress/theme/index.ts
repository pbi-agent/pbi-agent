import type { Theme } from 'vitepress'
import DefaultTheme from 'vitepress/theme'
import Gallery from './Gallery.vue'
import Shot from './Shot.vue'
import './custom.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('Gallery', Gallery)
    app.component('Shot', Shot)
  }
} satisfies Theme
