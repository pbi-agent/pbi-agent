<script setup lang="ts">
import type shots from './shots.json'
import Shot from './Shot.vue'

/* An index in pictures. Each item leads to its section on the page. */
defineProps<{
  items: { shot: keyof typeof shots; title: string; text: string; link: string }[]
}>()
</script>

<template>
  <ul class="gallery">
    <li v-for="item in items" :key="item.link">
      <a :href="item.link">
        <Shot :name="item.shot" thumb />
        <strong>{{ item.title }}</strong>
        <span>{{ item.text }}</span>
      </a>
    </li>
  </ul>
</template>

<style>
.vp-doc .gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 20px 12px;
  margin: 24px 0;
  padding: 0;
  list-style: none;
}

.vp-doc .gallery li {
  margin: 0;
}

.vp-doc .gallery a {
  display: flex;
  flex-direction: column;
  color: var(--vp-c-text-2);
  font-size: 13px;
  font-weight: 400;
  line-height: 20px;
  text-decoration: none;
}

.vp-doc .gallery strong {
  color: var(--vp-c-text-1);
  font-size: 14px;
}

.vp-doc .gallery .shot {
  display: grid;
  align-items: center;
  aspect-ratio: 4 / 3;
  margin: 0 0 8px;
  border: 1px solid var(--vp-c-divider);
  border-radius: 10px;
  padding: 0;
  transition: border-color 0.25s;
}

.vp-doc .gallery a:focus-visible .shot {
  border-color: var(--vp-c-brand-1);
}

@media (hover: hover) {
  .vp-doc .gallery a:hover .shot {
    border-color: var(--vp-c-brand-1);
  }
}

@media (min-width: 640px) {
  .vp-doc .gallery {
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 24px 16px;
  }
}
</style>
