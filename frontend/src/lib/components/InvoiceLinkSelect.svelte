<script lang="ts">
	import type { InvoiceEntry } from '$lib/api/types.js';
	import { formatFiscalMes, formatUsd, previousFiscalMes } from '$lib/utils/format.js';

	let { id, value = $bindable(null), invoices, fiscalMes, nfId = null, disabled = false }: {
		id: string;
		value?: number | null;
		invoices: InvoiceEntry[];
		/** Fiscal month of the NF; the invoice comes from the month before. */
		fiscalMes: string;
		nfId?: number | null;
		disabled?: boolean;
	} = $props();

	const month = $derived(previousFiscalMes(fiscalMes));
	// Keep the current link listed even if a fiscal month was edited after linking.
	const options = $derived(
		invoices.filter(
			(inv) => (inv.fiscal_mes === month && inv.nf_id == null) || (nfId != null && inv.nf_id === nfId)
		)
	);
</script>

<div class="space-y-2">
	<label for={id} class="text-sm font-medium">Invoice de {formatFiscalMes(month)}</label>
	<select
		{id}
		class="flex h-9 w-full rounded-md border border-input bg-inset px-3 py-1 text-sm shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-50"
		bind:value
		{disabled}
	>
		<option value={null}>Sem invoice</option>
		{#each options as inv (inv.id)}
			<option value={inv.id}>
				{inv.company ?? 'Invoice'} · {formatUsd(inv.subtotal_usd)} · {formatFiscalMes(inv.fiscal_mes)}
			</option>
		{/each}
	</select>
	{#if options.length === 0}
		<p class="text-xs text-muted-foreground">Nenhuma invoice disponível em {formatFiscalMes(month)}.</p>
	{/if}
</div>
