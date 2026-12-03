<template>
  <section class="page" data-module="broken_links">
    <header class="page-head">
      <div>
        <h2>断链检索</h2>
        <p class="page-desc">按断开的实际层级集中定位断链，再在钻孔链路办理补正回执；归属签认前断链孔不计入任一项目的结题材料。</p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload" type="button" @click="load">刷新</button>
      </div>
    </header>

    <!-- 按断开的实际层级筛选 -->
    <div class="level-bar" data-testid="level-bar">
      <button class="level-chip" :class="{ active: activeLevel === '' }" data-testid="level-all" type="button" @click="selectLevel('')">
        全部层级
      </button>
      <button
        v-for="lv in levels"
        :key="lv.level"
        class="level-chip"
        :class="{ active: activeLevel === lv.level }"
        :data-testid="`level-${lv.level}`"
        type="button"
        @click="selectLevel(lv.level)"
      >
        {{ lv.label }}（{{ lv.count }}）
      </button>
    </div>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>对象编号</th>
          <th>所在模块</th>
          <th>断链层级</th>
          <th>断裂原因</th>
          <th>候选/缺失</th>
          <th>补正回执</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in items" :key="item.key" :data-testid="`broken-${item.对象编号}`">
          <td>{{ item.对象编号 }}</td>
          <td>{{ item.module_label }}</td>
          <td><span class="level-tag">{{ item.level_label }}</span></td>
          <td>{{ item.detail }}</td>
          <td>
            <template v-if="item.candidates && item.candidates.length">
              <span v-for="c in item.candidates" :key="c.id" class="candidate-tag">
                {{ c.项目编号 || c.钻孔编号 || c.层序编号 || c.样品编号 || c.报告编号 || c.id }}
              </span>
            </template>
            <span v-else-if="item.missing_materials && item.missing_materials.length">
              缺：{{ item.missing_materials.join('、') }}
            </span>
            <span v-else>—</span>
          </td>
          <td>
            <span v-if="item.repair" :class="receiptClass(item.repair.status)">
              {{ item.repair.回执编号 }}（{{ item.repair.status }}）
            </span>
            <span v-else class="muted">未办理</span>
          </td>
          <td class="row-actions">
            <button class="link" :data-testid="`repair-${item.对象编号}`" type="button" @click="openReceipt(item)">
              {{ item.repair ? '查看回执' : '办理补正' }}
            </button>
            <button
              v-if="item.module === 'borehole_record'"
              class="link"
              :data-testid="`chain-${item.对象编号}`"
              type="button"
              @click="openChain(item.对象编号)"
            >
              钻孔链路
            </button>
          </td>
        </tr>
        <tr v-if="!items.length">
          <td colspan="7" class="empty-state">当前层级没有断链</td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <span>共 {{ total }} 条断链</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-if="notice" class="notice-text">{{ notice }}</span>
    </footer>

    <!-- 补正回执弹窗：在钻孔链路上办理 -->
    <div v-if="receipt" class="modal-backdrop" data-testid="receipt-modal">
      <div class="modal wide-modal">
        <h3>
          补正回执 — {{ receipt.回执编号 }}
          <span :class="receiptClass(receipt.status)">{{ receipt.status }}</span>
        </h3>

        <div class="detail-grid">
          <div class="detail-field"><label>对象编号</label><span>{{ receipt.对象编号 }}</span></div>
          <div class="detail-field"><label>断链层级</label><span>{{ receipt.断链层级标签 }}</span></div>
          <div class="detail-field"><label>受理岗位</label><span>{{ receipt.受理岗位 }}</span></div>
          <div class="detail-field"><label>受理时间</label><span>{{ receipt.创建时间 }}</span></div>
          <div class="detail-field span-2"><label>原断链</label><span>{{ receipt.原断链 }}</span></div>
          <div class="detail-field span-2" v-if="receipt.候选项目 && receipt.候选项目.length">
            <label>候选项目（存在两份材料时不按名称自动分配）</label>
            <span>
              <span v-for="c in receipt.候选项目" :key="c.项目编号" class="candidate-tag">
                {{ c.项目名称 }}（{{ c.项目编号 }}）
              </span>
            </span>
          </div>
        </div>

        <!-- 复核中：列出待核责任及材料 -->
        <div v-if="receipt.待核责任" class="duty-panel" data-testid="pending-duties">
          <h4>待核责任及材料（签认前不计入任一项目）</h4>
          <p>待核责任方：{{ receipt.待核责任.待核责任方.join('、') }}</p>
          <p>待核材料：{{ receipt.待核责任.待核材料.join('、') || '—' }}</p>
          <p>{{ receipt.待核责任.要求 }}</p>
        </div>

        <!-- 材料清单：谁提供实际补正的证据 -->
        <h4>补正材料</h4>
        <table class="data-table inner-table" data-testid="material-list">
          <thead>
            <tr><th>材料名称</th><th>类型</th><th>项目编号</th><th>提供人</th><th>核真结果</th><th>提交时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="(m, idx) in receipt.材料清单" :key="idx">
              <td>{{ m.材料名称 }}</td>
              <td>{{ m.材料类型 || '—' }}</td>
              <td>{{ m.项目编号 }}</td>
              <td>{{ m.提供人 || '—' }}</td>
              <td>{{ m.核真结果 }}</td>
              <td>{{ m.提交时间 }}</td>
            </tr>
            <tr v-if="!receipt.材料清单 || !receipt.材料清单.length">
              <td colspan="6" class="empty-state">尚未提交补正材料</td>
            </tr>
          </tbody>
        </table>
        <form v-if="receipt.status !== '已恢复'" class="inline-form" @submit.prevent="submitMaterial">
          <input v-model="materialForm.材料名称" data-testid="material-name" placeholder="材料名称" required />
          <input v-model="materialForm.材料类型" data-testid="material-type" placeholder="材料类型（派工签认/收料单）" />
          <input v-model="materialForm.项目编号" data-testid="material-project" placeholder="项目编号" required />
          <input v-model="materialForm.提供人" data-testid="material-provider" placeholder="提供人" />
          <button class="btn" data-testid="material-submit" type="submit" :disabled="busy">提交材料</button>
        </form>

        <!-- 转交记录与转交 -->
        <h4>转交记录</h4>
        <ul class="transfer-list" data-testid="transfer-list">
          <li v-for="(t, idx) in receipt.转交记录" :key="idx">
            {{ t.时间 }}：{{ t.从 }} → {{ t.到 }}<span v-if="t.说明">（{{ t.说明 }}）</span>
          </li>
          <li v-if="!receipt.转交记录 || !receipt.转交记录.length" class="muted">暂无转交</li>
        </ul>
        <form v-if="receipt.status !== '已恢复'" class="inline-form" @submit.prevent="submitTransfer">
          <select v-model="transferForm.目标岗位" data-testid="transfer-target" required>
            <option value="" disabled>选择目标岗位</option>
            <option v-for="post in TRANSFER_POSTS" :key="post" :value="post">{{ post }}</option>
          </select>
          <input v-model="transferForm.说明" data-testid="transfer-note" placeholder="转交说明" />
          <button class="btn" data-testid="transfer-submit" type="submit" :disabled="busy">转交</button>
        </form>

        <!-- 归属签署（缺项目层级） -->
        <template v-if="receipt.断链层级 === 'project_register' && receipt.status !== '已恢复'">
          <h4>归属签署</h4>
          <form class="inline-form" @submit.prevent="submitSign">
            <input v-model="signForm.签署人" data-testid="sign-user" placeholder="签署人" required />
            <select v-if="receipt.候选项目 && receipt.候选项目.length" v-model="signForm.归属项目编号" data-testid="sign-project" required>
              <option value="" disabled>选择归属项目</option>
              <option v-for="c in receipt.候选项目" :key="c.项目编号" :value="c.项目编号">
                {{ c.项目名称 }}（{{ c.项目编号 }}）
              </option>
            </select>
            <input v-else v-model="signForm.归属项目编号" data-testid="sign-project" placeholder="归属项目编号" required />
            <input v-model="signForm.处理理由" data-testid="sign-reason" placeholder="处理理由（两份材料时必填）" />
            <button class="btn primary" data-testid="sign-submit" type="submit" :disabled="busy">签署归属</button>
          </form>
        </template>

        <!-- 确认实际修复（非归属类断链） -->
        <template v-if="receipt.断链层级 !== 'project_register' && receipt.status !== '已恢复'">
          <h4>确认实际修复</h4>
          <form class="inline-form" @submit.prevent="submitConfirm">
            <input v-model="confirmForm.确认人" data-testid="confirm-user" placeholder="确认人（资料员）" />
            <button class="btn primary" data-testid="confirm-submit" type="submit" :disabled="busy">确认实际修复</button>
          </form>
        </template>

        <!-- 已恢复：签署信息 -->
        <div v-if="receipt.status === '已恢复'" class="sign-panel" data-testid="sign-info">
          <h4>归属签署</h4>
          <p v-if="receipt.归属签署人">
            {{ receipt.归属签署人 }} 于 {{ receipt.签署时间 }} 签署归属 {{ receipt.归属项目编号 }}
          </p>
          <p v-if="receipt.处理理由">处理理由：{{ receipt.处理理由 }}</p>
          <p v-if="receipt.确认人">确认人：{{ receipt.确认人 }}</p>
          <p>恢复时间：{{ receipt.恢复时间 }}</p>
        </div>

        <!-- 钻孔链路（断链孔为钻孔时内嵌展示） -->
        <template v-if="receipt.所属模块 === 'borehole_record'">
          <h4>
            钻孔链路
            <button class="link" data-testid="toggle-chain" type="button" @click="toggleReceiptChain">
              {{ showReceiptChain ? '收起' : '展开' }}
            </button>
          </h4>
          <div v-if="showReceiptChain && receiptChain" class="chain-panel" data-testid="receipt-chain">
            <p>
              实际关联项目：
              <strong>{{ receiptChain.actual_project.status }}</strong>
              <template v-if="receiptChain.actual_project.project">
                {{ receiptChain.actual_project.project.项目名称 }}（{{ receiptChain.actual_project.project.项目编号 }}）
              </template>
              <template v-else-if="receiptChain.actual_project.candidates.length">
                候选：{{ receiptChain.actual_project.candidates.map((c: any) => c.项目编号).join('、') }}
              </template>
            </p>
            <p>
              地层 {{ receiptChain.stratum_layers.length }} 层 · 土样 {{ receiptChain.soil_samples.length }} 件 ·
              日志 {{ receiptChain.drilling_logs.length }} 条 · 原位测试 {{ receiptChain.in_situ_tests.length }} 条
            </p>
          </div>
        </template>

        <div class="page-actions">
          <button class="btn" type="button" @click="closeReceipt">关闭</button>
        </div>
      </div>
    </div>

    <!-- 钻孔链路弹窗 -->
    <div v-if="chain" class="modal-backdrop" data-testid="chain-modal">
      <div class="modal wide-modal">
        <h3>钻孔链路 — {{ chain.borehole.钻孔编号 }}</h3>
        <div class="detail-grid">
          <div class="detail-field"><label>所属项目（原值）</label><span>{{ chain.borehole.所属项目 || '—' }}</span></div>
          <div class="detail-field"><label>钻孔状态</label><span>{{ chain.borehole.status }}</span></div>
          <div class="detail-field span-2">
            <label>实际关联项目</label>
            <span>
              <strong>{{ chain.actual_project.status }}</strong>
              <template v-if="chain.actual_project.project">
                {{ chain.actual_project.project.项目名称 }}（{{ chain.actual_project.project.项目编号 }}）
              </template>
              <template v-else-if="chain.actual_project.candidates.length">
                候选：{{ chain.actual_project.candidates.map((c: any) => `${c.项目名称}（${c.项目编号}）`).join('、') }}
              </template>
            </span>
          </div>
        </div>
        <p>
          地层 {{ chain.stratum_layers.length }} 层 · 土样 {{ chain.soil_samples.length }} 件 ·
          日志 {{ chain.drilling_logs.length }} 条 · 原位测试 {{ chain.in_situ_tests.length }} 条 ·
          水文 {{ chain.groundwater_obs.length }} 条 · 岩样 {{ chain.rock_samples.length }} 件
        </p>
        <h4>补正回执</h4>
        <ul class="transfer-list" data-testid="chain-receipts">
          <li v-for="r in chain.repair_receipts" :key="r.id">
            {{ r.回执编号 }}（{{ r.status }}）— {{ r.原断链 }}
            <button class="link" type="button" @click="openReceiptById(r.id)">查看回执</button>
          </li>
          <li v-if="!chain.repair_receipts.length" class="muted">本孔暂无补正回执</li>
        </ul>
        <div class="page-actions">
          <button class="btn" type="button" @click="chain = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  addRepairMaterial,
  confirmRepair,
  fetchBoreholeChain,
  fetchBrokenLinks,
  fetchRepairDetail,
  openRepair,
  signRepair,
  transferRepair,
} from '@/api/backend-service'

const TRANSFER_POSTS = ['项目登记岗', '资料员', '东坡验收员', '西坡验收员', '归属组']

const items = ref<any[]>([])
const levels = ref<any[]>([])
const total = ref(0)
const activeLevel = ref('')
const errorMessage = ref('')
const notice = ref('')
const busy = ref(false)

const receipt = ref<any>(null)
const receiptChain = ref<any>(null)
const showReceiptChain = ref(false)
const chain = ref<any>(null)

const materialForm = reactive({ 材料名称: '', 材料类型: '', 项目编号: '', 提供人: '' })
const transferForm = reactive({ 目标岗位: '', 说明: '' })
const signForm = reactive({ 签署人: '', 归属项目编号: '', 处理理由: '' })
const confirmForm = reactive({ 确认人: '' })

function receiptClass(status: string): string {
  if (status === '已恢复') return 'receipt-tag restored'
  if (status === '复核中') return 'receipt-tag reviewing'
  return 'receipt-tag pending'
}

async function load() {
  errorMessage.value = ''
  try {
    const payload = await fetchBrokenLinks(activeLevel.value)
    items.value = payload.items
    total.value = payload.total
    levels.value = payload.levels
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '断链检索失败'
  }
}

function selectLevel(level: string) {
  activeLevel.value = level
  void load()
}

async function guard(action: () => Promise<void>) {
  busy.value = true
  errorMessage.value = ''
  try {
    await action()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function refreshReceipt(id: number) {
  receipt.value = await fetchRepairDetail(id)
  receiptChain.value = null
  showReceiptChain.value = false
}

/** 办理补正：同一孔同一层只受理一次，已受理则回查原回执。 */
async function openReceipt(item: any) {
  await guard(async () => {
    const result = await openRepair({ module: item.module, entry_id: item.entry_id, level: item.level })
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notice.value = result.message
    await refreshReceipt(result.receipt.id)
    await load()
  })
}

async function openReceiptById(id: number) {
  await guard(async () => {
    chain.value = null
    await refreshReceipt(id)
  })
}

async function submitMaterial() {
  await guard(async () => {
    const result = await addRepairMaterial(receipt.value.id, { ...materialForm })
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notice.value = result.message
    materialForm.材料名称 = ''
    materialForm.材料类型 = ''
    materialForm.项目编号 = ''
    materialForm.提供人 = ''
    await refreshReceipt(receipt.value.id)
    await load()
  })
}

async function submitTransfer() {
  await guard(async () => {
    const result = await transferRepair(receipt.value.id, { ...transferForm })
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notice.value = result.message
    transferForm.目标岗位 = ''
    transferForm.说明 = ''
    await refreshReceipt(receipt.value.id)
    await load()
  })
}

async function submitSign() {
  await guard(async () => {
    const result = await signRepair(receipt.value.id, { ...signForm })
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notice.value = result.restored
      ? `${result.message}，可从钻孔详情查实际关联的项目`
      : result.message
    signForm.签署人 = ''
    signForm.归属项目编号 = ''
    signForm.处理理由 = ''
    await refreshReceipt(receipt.value.id)
    await load()
  })
}

async function submitConfirm() {
  await guard(async () => {
    const result = await confirmRepair(receipt.value.id, confirmForm.确认人)
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    notice.value = result.message
    confirmForm.确认人 = ''
    await refreshReceipt(receipt.value.id)
    await load()
  })
}

async function toggleReceiptChain() {
  showReceiptChain.value = !showReceiptChain.value
  if (showReceiptChain.value && !receiptChain.value) {
    receiptChain.value = await fetchBoreholeChain(receipt.value.对象编号)
  }
}

async function openChain(boreholeId: string) {
  await guard(async () => {
    chain.value = await fetchBoreholeChain(boreholeId)
  })
}

function closeReceipt() {
  receipt.value = null
  receiptChain.value = null
  showReceiptChain.value = false
}

onMounted(load)
</script>

<style scoped>
.level-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.level-chip {
  border: 1px solid var(--border); background: #fff; border-radius: 16px;
  padding: 4px 12px; cursor: pointer; font-size: 13px;
}
.level-chip.active { background: var(--brand); border-color: var(--brand); color: #fff; }
.level-tag { padding: 2px 8px; background: #fee2e2; color: #b91c1c; border-radius: 10px; font-size: 12px; }
.candidate-tag {
  display: inline-block; padding: 1px 8px; margin: 1px 2px;
  background: #dbeafe; color: #1e40af; border-radius: 10px; font-size: 12px;
}
.receipt-tag { padding: 1px 8px; border-radius: 10px; font-size: 12px; }
.receipt-tag.pending { background: #fef3c7; color: #92400e; }
.receipt-tag.reviewing { background: #dbeafe; color: #1e40af; }
.receipt-tag.restored { background: #dcfce7; color: #166534; }
.muted { color: var(--muted); }
.notice-text { color: #166534; }

.wide-modal { max-width: 720px; width: min(720px, 100%); }
.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 12px 0; }
.detail-field { display: flex; flex-direction: column; }
.detail-field.span-2 { grid-column: span 2; }
.detail-field label { font-size: 11px; color: var(--muted); }
.detail-field span { font-size: 14px; }

.inner-table { margin-bottom: 8px; }
.inline-form { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 14px; }
.inline-form input, .inline-form select {
  border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; font-size: 13px;
}
.transfer-list { margin: 4px 0 10px; padding-left: 18px; font-size: 13px; }
.duty-panel {
  margin: 10px 0; padding: 10px 12px; background: #eff6ff;
  border: 1px solid #bfdbfe; border-radius: 8px; font-size: 13px;
}
.sign-panel {
  margin: 10px 0; padding: 10px 12px; background: #f0fdf4;
  border: 1px solid #bbf7d0; border-radius: 8px; font-size: 13px;
}
.chain-panel {
  margin: 6px 0 10px; padding: 10px 12px; background: #f8fafc;
  border: 1px solid var(--border); border-radius: 8px; font-size: 13px;
}
h4 { margin: 14px 0 6px; }
</style>
