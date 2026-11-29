<template>
  <section class="manual-panel" data-testid="manual-sampling-panel">
    <header class="panel-head">
      <div>
        <h3>人工采样与正式来源</h3>
        <p class="panel-desc">
          河段无可用设备时，可在这里登记人工采样委托；实验室只采用一份正式结果，
          另一份合格结果独立留作参考。
        </p>
      </div>
      <div class="panel-scope">
        <label>
          <span>河段</span>
          <input v-model="segment" data-testid="manual-segment" />
        </label>
        <label>
          <span>时段</span>
          <input v-model="period" data-testid="manual-period" />
        </label>
        <button class="btn" type="button" data-testid="manual-refresh" @click="refresh">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="manual-error">{{ errorMessage }}</p>

    <article v-if="availability" class="panel-block" data-testid="station-availability">
      <div class="panel-row">
        <strong>{{ availability.河段 }}</strong>
        <span class="badge" :class="stateClass">{{ availability.状态 }}</span>
        <span class="hint">{{ availability.空态原因 || '设备在线，可直接上报' }}</span>
      </div>
      <p v-if="availability.覆盖站点.length" class="hint">
        覆盖站点：
        <span v-for="station in availability.覆盖站点" :key="station.id">
          {{ station.站点名称 }}（{{ station.设备状态 }}）
        </span>
      </p>
      <p v-if="availability.覆盖范围外在线设备.length" class="hint muted" data-testid="out-of-coverage">
        覆盖范围外在线设备不计入本河段：
        <span v-for="station in availability.覆盖范围外在线设备" :key="station.id">
          {{ station.站点名称 }}
        </span>
      </p>
    </article>

    <form
      v-if="availability?.可以登记人工采样"
      class="panel-form"
      data-testid="commission-form"
      @submit.prevent="submitCommission"
    >
      <label>
        <span>现场人</span>
        <input v-model="sitePerson" data-testid="commission-site-person" required />
      </label>
      <button class="btn primary" type="submit" :disabled="busy">登记人工采样委托</button>
    </form>

    <table v-if="commissions.length" class="data-table compact">
      <thead>
        <tr>
          <th>委托编号</th>
          <th>状态</th>
          <th>现场人</th>
          <th>开始时间</th>
          <th>站点恢复时点</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in commissions" :key="item.id" :data-testid="`commission-${item.id}`">
          <td>{{ item.委托编号 }}</td>
          <td>{{ item.状态 }}</td>
          <td>{{ item.现场人 }}</td>
          <td>{{ item.开始时间 || '—' }}</td>
          <td>{{ item.站点恢复时点 || '—' }}</td>
          <td class="row-actions">
            <button
              v-if="item.状态 === '待接单'"
              class="link"
              type="button"
              :data-testid="`accept-${item.id}`"
              @click="accept(item.id)"
            >
              接单
            </button>
            <button
              v-if="item.状态 === '已接单' || item.状态 === '已送检'"
              class="link"
              type="button"
              :data-testid="`consume-${item.id}`"
              @click="consume(item.id)"
            >
              接收现场值
            </button>
          </td>
        </tr>
      </tbody>
    </table>

    <article v-if="confirmation" class="panel-block" data-testid="source-confirmation">
      <div class="panel-row">
        <strong>本时段来源确认</strong>
        <span class="badge" :class="confirmation.待确认来源 ? 'warn' : 'ok'">
          {{ confirmation.待确认来源 ? '待确认' : confirmation.正式来源 ? `已采用${confirmation.正式来源.来源}` : '单份结果' }}
        </span>
        <span class="hint">合格结果 {{ confirmation.合格结果数 }} 份</span>
      </div>
      <div v-if="confirmation.可以确认来源" class="row-actions">
        <button
          v-for="candidate in confirmation.候选来源"
          :key="candidate.结果id"
          class="btn"
          type="button"
          :data-testid="`adopt-${candidate.结果id}`"
          @click="adopt(candidate.结果id)"
        >
          采用{{ candidate.来源 }}结果为正式来源
        </button>
      </div>
    </article>

    <article v-if="traced" class="panel-block" data-testid="manual-trace">
      <div class="panel-row">
        <strong>事后追溯</strong>
        <span class="hint">
          委托开始 {{ traced.人工委托.开始时间 || '—' }} ·
          现场人 {{ traced.人工委托.现场人 || '—' }} ·
          站点恢复 {{ traced.站点恢复时点 || '—' }}
        </span>
      </div>
      <table v-if="traced.样本结果.length" class="data-table compact">
        <thead>
          <tr>
            <th>来源</th>
            <th>瓶号</th>
            <th>pH值</th>
            <th>溶解氧</th>
            <th>氨氮浓度</th>
            <th>采用</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in traced.样本结果" :key="row.结果id">
            <td>{{ row.来源 }}</td>
            <td>{{ row.瓶号 || '—' }}</td>
            <td>{{ row.pH值 }}</td>
            <td>{{ row.溶解氧 }}</td>
            <td>{{ row.氨氮浓度 }}</td>
            <td>{{ row.采用 }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="traced.复核任务.复核编号" class="hint" data-testid="recheck-info">
        复核 {{ traced.复核任务.复核编号 }} ·
        {{ traced.复核任务.沿人工委托出船 ? '沿人工委托出船' : '独立出船' }} ·
        备用瓶 {{ traced.复核任务.备用瓶保管人 || '未登记' }} 保管 ·
        接手人 {{ traced.复核任务.接手人 || '待派工' }}
      </p>
    </article>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptCommission,
  adoptResult,
  consumeCommission,
  listCommissions,
  registerCommission,
  stationAvailability,
  trace,
} from '@/api/manual-sampling'
import type { Commission, StationAvailability, SourceConfirmation, Trace } from '@/api/manual-sampling'

const segment = ref('西河')
const period = ref('2026-11-29 上午')
const sitePerson = ref('')
const availability = ref<StationAvailability | null>(null)
const commissions = ref<Commission[]>([])
const confirmation = ref<SourceConfirmation | null>(null)
const traced = ref<Trace | null>(null)
const errorMessage = ref('')
const busy = ref(false)

const stateClass = computed(() => {
  if (availability.value?.状态 === '可用') return 'ok'
  if (availability.value?.状态 === '设备掉线') return 'warn'
  return 'muted'
})

function report(error: unknown, fallback: string) {
  errorMessage.value = error instanceof Error ? error.message : fallback
}

async function refresh() {
  errorMessage.value = ''
  try {
    availability.value = await stationAvailability(segment.value)
    commissions.value = (await listCommissions(segment.value, period.value)).items
    traced.value = await trace(segment.value, period.value)
    confirmation.value = null
  } catch (error) {
    report(error, '人工采样状态读取失败')
  }
}

async function submitCommission() {
  busy.value = true
  errorMessage.value = ''
  try {
    await registerCommission({
      segment: segment.value,
      period: period.value,
      site_person: sitePerson.value.trim(),
    })
    sitePerson.value = ''
    await refresh()
  } catch (error) {
    report(error, '人工采样委托登记失败')
  } finally {
    busy.value = false
  }
}

async function accept(id: number) {
  errorMessage.value = ''
  try {
    await acceptCommission(id)
    await refresh()
  } catch (error) {
    report(error, '接单失败')
  }
}

async function consume(id: number) {
  errorMessage.value = ''
  try {
    const result = await consumeCommission(id)
    confirmation.value = result.source_confirmation
    await refresh()
  } catch (error) {
    report(error, '现场值接收失败')
  }
}

async function adopt(resultId: number) {
  errorMessage.value = ''
  try {
    await adoptResult(resultId)
    confirmation.value = null
    await refresh()
  } catch (error) {
    report(error, '正式来源确认失败')
  }
}

onMounted(refresh)
</script>

<style scoped>
.manual-panel {
  margin: 16px 0;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 14px 16px;
}
.panel-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.panel-head h3 { margin: 0; font-size: 15px; }
.panel-desc { margin: 4px 0 0; color: var(--muted); font-size: 12px; max-width: 520px; }
.panel-scope { display: flex; gap: 8px; align-items: flex-end; }
.panel-scope label, .panel-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.panel-scope input, .panel-form input { border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; width: 130px; }
.panel-form { display: flex; gap: 10px; align-items: flex-end; margin: 12px 0; }
.panel-block { border-top: 1px solid #f0f2f5; padding: 10px 0; }
.panel-row { display: flex; gap: 10px; align-items: center; font-size: 13px; }
.badge { border-radius: 999px; padding: 2px 10px; font-size: 12px; background: #eef2ff; color: #3730a3; }
.badge.ok { background: #ecfdf3; color: #047857; }
.badge.warn { background: #fff7ed; color: #b45309; }
.badge.muted { background: #f1f5f9; color: #475569; }
.hint { color: var(--muted); font-size: 12px; }
.compact { margin-top: 8px; }
</style>
