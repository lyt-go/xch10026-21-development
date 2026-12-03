import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import BrokenLinksView from '@/views/BrokenLinksView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 断链检索是独立入口，必须放在 /:moduleKey 之前，否则会被当成模块 key。
    { path: '/broken_links', name: 'broken-links', component: BrokenLinksView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
