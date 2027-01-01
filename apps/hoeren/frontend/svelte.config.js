import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import gemeinsam from '../../../packages/ui/svelte.config.mjs';

// `vitePreprocess` übersetzt `<script lang="ts">` in den Komponenten.
// Mehr braucht es nicht: kein SvelteKit, keine weiteren Präprozessoren.
export default { ...gemeinsam, preprocess: vitePreprocess() };
