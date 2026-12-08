<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget') }}</h3>
          <span class="budget-readout">{{ formatCurrency(budget, currentCurrency) }}</span>
        </div>
        <input
          v-model.number="budget"
          class="budget-slider"
          type="range"
          min="0"
          :max="maxBudget"
          step="100"
          :aria-label="t('restocking.budget')"
          @input="onBudgetInput"
        />
        <div class="slider-scale">
          <span>{{ formatCurrency(0, currentCurrency) }}</span>
          <span>{{ t('restocking.budgetMax') }}: {{ formatCurrency(maxBudget, currentCurrency) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.summary.selectedTotal') }}</div>
          <div class="stat-value">{{ formatCurrency(selectedTotal, currentCurrency) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.summary.remainingBudget') }}</div>
          <div class="stat-value">{{ formatCurrency(remainingBudget, currentCurrency) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.summary.longestLeadTime') }}</div>
          <div class="stat-value">{{ t('restocking.summary.days', { count: longestLeadTime }) }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ items.length }})</h3>
          <button
            class="place-order-btn"
            type="button"
            :disabled="selectedItems.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="confirmation" class="confirmation">{{ confirmation }}</div>
        <div v-if="submitError" class="error">{{ submitError }}</div>
        <div v-if="reloadError" class="error">{{ reloadError }}</div>

        <div v-if="items.length === 0" class="empty-state">{{ t('restocking.noRecommendations') }}</div>
        <div v-else class="table-container" :class="{ refreshing }">
          <table>
            <thead>
              <tr>
                <th class="col-check">{{ t('restocking.table.include') }}</th>
                <th>{{ t('restocking.table.sku') }} / {{ t('restocking.table.itemName') }}</th>
                <th class="col-num">{{ t('restocking.table.quantity') }}</th>
                <th class="col-num">{{ t('restocking.table.unitCost') }}</th>
                <th class="col-num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="col-num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.item_sku">
                <td class="col-check">
                  <input
                    v-model="selectedSkus"
                    type="checkbox"
                    :value="item.item_sku"
                    :aria-label="item.item_sku"
                  />
                </td>
                <td>
                  <strong>{{ item.item_sku }}</strong>
                  <div class="item-name">{{ item.item_name }}</div>
                </td>
                <td class="col-num">
                  {{ item.quantity }}
                  <span v-if="item.partial" class="badge warning" :title="t('restocking.partialHint')">
                    {{ t('restocking.partial') }}
                  </span>
                </td>
                <td class="col-num">{{ formatCurrencyWithDecimals(item.unit_cost, currentCurrency, 2) }}</td>
                <td class="col-num"><strong>{{ formatCurrencyWithDecimals(item.line_total, currentCurrency, 2) }}</strong></td>
                <td class="col-num">{{ item.lead_time_days }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const DEBOUNCE_MS = 250

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()

    const loading = ref(true)      // initial load only; keeps the slider mounted during later reloads
    const refreshing = ref(false)  // slider-triggered reload in flight
    const error = ref(null)
    const reloadError = ref(null)
    const submitError = ref(null)
    const confirmation = ref(null)
    const submitting = ref(false)

    const budget = ref(0)          // slider value (USD)
    const maxBudget = ref(0)
    const loadedBudget = ref(0)    // budget the displayed recommendations were computed for
    const items = ref([])
    const selectedSkus = ref([])

    let debounceTimer = null
    let requestId = 0

    // Each call gets an incrementing id; only the latest request may apply its
    // response, so a slow earlier response cannot overwrite a newer one.
    const loadRecommendations = async (requestedBudget) => {
      const myId = ++requestId
      try {
        const data = await api.getRestockRecommendations(requestedBudget)
        if (myId !== requestId) return
        applyRecommendations(data)
        return data
      } catch (err) {
        if (myId !== requestId) return
        throw err
      } finally {
        if (myId === requestId) refreshing.value = false
      }
    }

    const applyRecommendations = (data) => {
      items.value = data.items
      loadedBudget.value = data.budget
      // Reset selection to "all checked" whenever recommendations change
      selectedSkus.value = data.items.map(i => i.item_sku)
    }

    const loadInitial = async () => {
      try {
        loading.value = true
        error.value = null
        // No budget sent: server defaults to its max, so one call gives both
        // max_budget (slider range) and the first table.
        const myId = requestId + 1
        const data = await loadRecommendations(undefined)
        if (data && myId === requestId) {
          maxBudget.value = data.max_budget
          budget.value = data.max_budget
        }
      } catch (err) {
        error.value = t('restocking.loadFailed') + ': ' + err.message
      } finally {
        loading.value = false
      }
    }

    const reload = async () => {
      refreshing.value = true
      reloadError.value = null
      try {
        await loadRecommendations(budget.value)
      } catch (err) {
        reloadError.value = t('restocking.loadFailed') + ': ' + err.message
      }
    }

    // Debounce so dragging the slider does not fire a request per step
    const onBudgetInput = () => {
      confirmation.value = null
      if (debounceTimer) clearTimeout(debounceTimer)
      debounceTimer = setTimeout(reload, DEBOUNCE_MS)
    }

    // Summary is computed over checked rows only; the server's remaining_budget
    // assumes every recommended item is ordered.
    const selectedItems = computed(() => items.value.filter(i => selectedSkus.value.includes(i.item_sku)))
    const selectedTotal = computed(() => selectedItems.value.reduce((sum, i) => sum + i.line_total, 0))
    const remainingBudget = computed(() => loadedBudget.value - selectedTotal.value)
    const longestLeadTime = computed(() => Math.max(0, ...selectedItems.value.map(i => i.lead_time_days)))

    const placeOrder = async () => {
      if (selectedItems.value.length === 0 || submitting.value) return
      submitting.value = true
      submitError.value = null
      confirmation.value = null
      try {
        const order = await api.submitRestockOrder({
          items: selectedItems.value.map(i => ({ item_sku: i.item_sku, quantity: i.quantity })),
          // Budget the shown recommendations were computed for (not the slider,
          // which may have moved during a pending debounce)
          budget: loadedBudget.value
        })
        confirmation.value = t('restocking.orderPlaced', {
          orderNumber: order.order_number,
          days: order.lead_time_days
        })
        // Stock changed, so recommendations are stale
        await reload()
      } catch (err) {
        submitError.value = err.response?.data?.detail || t('restocking.orderFailed')
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadInitial)

    onBeforeUnmount(() => {
      if (debounceTimer) clearTimeout(debounceTimer)
      // Invalidate in-flight requests so they do not touch unmounted state
      requestId++
    })

    return {
      t,
      currentCurrency,
      formatCurrency,
      formatCurrencyWithDecimals,
      loading,
      refreshing,
      error,
      reloadError,
      submitError,
      confirmation,
      submitting,
      budget,
      maxBudget,
      items,
      selectedSkus,
      selectedItems,
      selectedTotal,
      remainingBudget,
      longestLeadTime,
      onBudgetInput,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-readout {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #2563eb;
  cursor: pointer;
}

.slider-scale {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.col-check {
  width: 70px;
}

.col-num {
  text-align: right;
}

th.col-num {
  text-align: right;
}

.item-name {
  font-size: 0.813rem;
  color: #64748b;
}

.badge {
  margin-left: 0.5rem;
}

.table-container.refreshing {
  opacity: 0.6;
  transition: opacity 0.15s ease;
}

.place-order-btn {
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.confirmation {
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
  font-size: 0.938rem;
}

.empty-state {
  text-align: center;
  padding: 2rem;
  color: #64748b;
  font-size: 0.938rem;
}
</style>
