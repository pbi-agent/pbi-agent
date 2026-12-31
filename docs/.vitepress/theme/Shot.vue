<script setup lang="ts">
import { withBase } from 'vitepress'
import shots from './shots.json'

/*
 * A picture of the real app in the reader's theme, with its own version for phones.
 * shots.json holds the size of each file in public/shots: desktop, then phone.
 * card-* is a whole form, shown with air around it. ask-* is part of one.
 */
const { name, alt = '', thumb = false } = defineProps<{
  name: keyof typeof shots
  alt?: string
  thumb?: boolean
}>()

const [desktop, phone] = shots[name]
const file = (theme: string, small: boolean) =>
  withBase(`/shots/${name}${small ? '-phone' : ''}-${theme}.avif`)
</script>

<template>
  <div class="shot" :class="[`shot-${name.split('-')[0]}`, { 'shot-thumb': thumb }]">
    <picture v-for="theme in ['light', 'dark']" :key="theme" :class="`shot-${theme}`">
      <source
        v-if="!thumb"
        media="(max-width: 639px)"
        :srcset="file(theme, true)"
        :width="phone[0]"
        :height="phone[1]"
      />
      <img
        :src="file(theme, thumb)"
        :width="(thumb ? phone : desktop)[0]"
        :height="(thumb ? phone : desktop)[1]"
        :alt="alt"
        loading="lazy"
        decoding="async"
      />
    </picture>
  </div>
</template>

<style>
.shot {
  --shot-chat: #f8fafc;
  --shot-form: #ffffff;

  margin: 16px -24px;
  border: solid var(--vp-c-divider);
  border-width: 1px 0;
  background: var(--shot-chat);
  overflow: hidden;
}

.dark .shot {
  --shot-chat: #09090b;
  --shot-form: #18181b;
}

.shot-ask {
  padding: 0 10px;
  background: var(--shot-form);
}

.shot-card {
  padding: 12px;
}

.shot img {
  width: 100%;
  max-width: 420px;
  height: auto;
  margin: 0 auto;
}

.shot-dark,
.dark .shot-light {
  display: none;
}

.dark .shot-dark {
  display: block;
}

/* A picture and the code that draws it read as one card. */
.vp-doc .shot + div[class*='language-'] {
  margin-top: -16px;
}

@media (min-width: 640px) {
  .shot {
    margin: 16px 0;
    border-width: 1px;
    border-radius: 12px;
  }

  .shot-card {
    padding: 24px;
  }

  .shot img {
    max-width: none;
  }

  .shot:has(+ div[class*='language-']) {
    border-bottom-left-radius: 0;
    border-bottom-right-radius: 0;
  }

  .vp-doc .shot + div[class*='language-'] {
    border: 1px solid var(--vp-c-divider);
    border-top: 0;
    border-radius: 0 0 12px 12px;
  }
}
</style>
