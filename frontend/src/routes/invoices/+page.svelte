<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/stores';
	import { toast } from 'svelte-sonner';
	import {
		ApiError,
		formatApiErrorMessage,
		invoiceParsePreview,
		createInvoice,
		listInvoices,
		deleteInvoice,
		invoicePdfPath,
		listFiscalMonths
	} from '$lib/api/client.js';
	import type { InvoiceEntry } from '$lib/api/types.js';
	import { formatFiscalMes, formatUsd, formatWithdrawDate } from '$lib/utils/format.js';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import FileDropZone from '$lib/components/FileDropZone.svelte';
	import FiscalMonthPicker from '$lib/components/FiscalMonthPicker.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import FilePreviewDialog from '$lib/components/FilePreviewDialog.svelte';
	import { Button } from '$lib/components/ui/button/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Trash2, FileText, Loader2 } from 'lucide-svelte';

	let items = $state<InvoiceEntry[]>([]);
	let months = $state<string[]>([]);
	let filterMonth = $state('');
	let loading = $state(true);

	let file = $state<File | null>(null);
	let previewing = $state(false);
	let saving = $state(false);
	let previewed = $state(false);
	let extractionError = $state<string | null>(null);
	let fiscalMes = $state('');
	let company = $state('');
	let invoiceNumber = $state('');
	let invoiceDate = $state('');
	let quantity = $state('');
	let unitPrice = $state('');
	let subtotal = $state('');

	let deleteTarget = $state<InvoiceEntry | null>(null);
	let deleteOpen = $state(false);
	let viewOpen = $state(false);
	let viewPath = $state<string | null>(null);
	let viewTitle = $state('');

	function showError(e: unknown, fallback: string) {
		toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : fallback);
	}

	async function load() {
		loading = true;
		try {
			items = await listInvoices(filterMonth || undefined);
		} catch (e) {
			showError(e, 'Falha ao carregar invoices');
		} finally {
			loading = false;
		}
	}

	onMount(async () => {
		filterMonth = $page.url.searchParams.get('fiscal_mes') ?? '';
		try {
			months = (await listFiscalMonths()).months;
		} catch {
			// non-critical
		}
	});

	$effect(() => {
		void filterMonth;
		load();
	});

	function resetUpload() {
		file = null;
		previewed = false;
		extractionError = null;
		fiscalMes = company = invoiceNumber = invoiceDate = quantity = unitPrice = subtotal = '';
	}

	const str = (v: number | string | null | undefined) => (v == null ? '' : String(v));

	async function analyze(selected: File[]) {
		if (selected.length === 0) return;
		previewing = true;
		try {
			const p = await invoiceParsePreview(selected[0]);
			extractionError = p.error;
			fiscalMes = p.fiscal_mes ?? filterMonth;
			company = str(p.company);
			invoiceNumber = str(p.invoice_number);
			invoiceDate = str(p.invoice_date);
			quantity = str(p.quantity);
			unitPrice = str(p.unit_price_usd);
			subtotal = str(p.subtotal_usd);
			previewed = true;
		} catch (e) {
			resetUpload();
			showError(e, 'Falha ao analisar invoice');
		} finally {
			previewing = false;
		}
	}

	/** Subtotal is what was received: quantity × unit price. Recompute it when either one is edited. */
	function recomputeSubtotal() {
		const q = Number(quantity);
		const u = Number(unitPrice);
		if (q > 0 && u > 0) subtotal = (Math.round(q * u * 100) / 100).toFixed(2);
	}

	async function save() {
		const q = Number(quantity);
		const u = Number(unitPrice);
		const s = Number(subtotal);
		if (!file || !/^\d{4}-\d{2}$/.test(fiscalMes)) {
			toast.error('Informe o mês fiscal (YYYY-MM)');
			return;
		}
		if (!(q > 0 && u > 0 && s > 0)) {
			toast.error('Quantidade, preço cheio e subtotal devem ser maiores que zero');
			return;
		}
		saving = true;
		try {
			await createInvoice(file, {
				fiscal_mes: fiscalMes,
				quantity: q,
				unit_price_usd: u,
				subtotal_usd: s,
				company: company.trim() || null,
				invoice_number: invoiceNumber.trim() || null,
				invoice_date: invoiceDate || null
			});
			toast.success('Invoice salva');
			resetUpload();
			await load();
		} catch (e) {
			showError(e, 'Falha ao salvar invoice');
		} finally {
			saving = false;
		}
	}

	function openPdf(item: InvoiceEntry) {
		viewTitle = `Invoice ${item.invoice_number ?? item.id} — ${item.company ?? ''}`;
		viewPath = invoicePdfPath(item.id);
		viewOpen = true;
	}

	async function confirmDelete() {
		if (!deleteTarget) return;
		try {
			await deleteInvoice(deleteTarget.id);
			toast.success('Invoice excluída');
			await load();
		} catch (e) {
			showError(e, 'Falha ao excluir invoice');
		}
	}

	const total = $derived(items.reduce((sum, i) => sum + i.subtotal_usd, 0));
</script>

<PageHeader
	title="Invoices"
	description="Invoices em USD: empresa (Bill To), fração de horas, preço cheio e valor recebido."
/>

<Card.Root class="mt-6">
	<Card.Header>
		<Card.Title class="text-base">Nova invoice</Card.Title>
	</Card.Header>
	<Card.Content class="space-y-4">
		<FileDropZone
			accept=".pdf"
			loading={previewing}
			bind:file
			label="Arraste o PDF da invoice ou clique para escolher"
			onchange={analyze}
		/>

		{#if previewed}
			{#if extractionError}
				<p class="text-sm text-destructive-foreground">
					Falha na extração: preencha os campos manualmente.
				</p>
			{/if}
			<div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
				<label class="space-y-1 text-sm lg:col-span-2">
					<span class="text-muted-foreground">Empresa (Bill To)</span>
					<Input type="text" bind:value={company} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Mês fiscal</span>
					<Input type="month" bind:value={fiscalMes} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Data da invoice</span>
					<Input type="date" bind:value={invoiceDate} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Nº da invoice</span>
					<Input type="text" bind:value={invoiceNumber} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Quantidade (fração das horas)</span>
					<Input type="number" step="0.01" min="0" bind:value={quantity} oninput={recomputeSubtotal} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Preço cheio (USD)</span>
					<Input type="number" step="0.01" min="0" bind:value={unitPrice} oninput={recomputeSubtotal} />
				</label>
				<label class="space-y-1 text-sm">
					<span class="text-muted-foreground">Subtotal recebido (USD)</span>
					<Input type="number" step="0.01" min="0" bind:value={subtotal} />
				</label>
			</div>
			<div class="flex justify-end gap-2">
				<Button variant="outline" onclick={resetUpload} disabled={saving}>Cancelar</Button>
				<Button onclick={save} disabled={saving}>
					{#if saving}<Loader2 class="h-4 w-4 animate-spin" />{/if}
					Salvar
				</Button>
			</div>
		{/if}
	</Card.Content>
</Card.Root>

<Card.Root class="mt-6">
	<Card.Header>
		<div class="flex flex-wrap items-center justify-between gap-3">
			<Card.Title class="text-base">Invoices</Card.Title>
			<div class="w-48">
				<FiscalMonthPicker bind:value={filterMonth} {months} />
			</div>
		</div>
	</Card.Header>
	<Card.Content>
		{#if loading}
			<Loader2 class="h-5 w-5 animate-spin text-muted-foreground" />
		{:else if items.length === 0}
			<p class="text-sm text-muted-foreground">Nenhuma invoice registrada.</p>
		{:else}
			<Table.Table>
				<Table.TableHeader>
					<Table.TableRow>
						<Table.TableHead>Mês fiscal</Table.TableHead>
						<Table.TableHead>Empresa</Table.TableHead>
						<Table.TableHead>Data</Table.TableHead>
						<Table.TableHead class="text-right">Quantidade</Table.TableHead>
						<Table.TableHead class="text-right">Preço cheio</Table.TableHead>
						<Table.TableHead class="text-right">Subtotal</Table.TableHead>
						<Table.TableHead></Table.TableHead>
					</Table.TableRow>
				</Table.TableHeader>
				<Table.TableBody>
					{#each items as item (item.id)}
						<Table.TableRow>
							<Table.TableCell>{formatFiscalMes(item.fiscal_mes)}</Table.TableCell>
							<Table.TableCell>{item.company ?? '—'}</Table.TableCell>
							<Table.TableCell>{formatWithdrawDate(item.invoice_date)}</Table.TableCell>
							<Table.TableCell class="text-right tabular-nums">{item.quantity}</Table.TableCell>
							<Table.TableCell class="text-right tabular-nums">{formatUsd(item.unit_price_usd)}</Table.TableCell>
							<Table.TableCell class="text-right tabular-nums font-medium">{formatUsd(item.subtotal_usd)}</Table.TableCell>
							<Table.TableCell class="text-right">
								<div class="flex justify-end gap-1">
									<Button variant="ghost" size="sm" aria-label="Ver PDF" onclick={() => openPdf(item)}>
										<FileText class="h-4 w-4" />
									</Button>
									<Button
										variant="ghost"
										size="sm"
										aria-label="Excluir invoice"
										onclick={() => {
											deleteTarget = item;
											deleteOpen = true;
										}}
									>
										<Trash2 class="h-4 w-4" />
									</Button>
								</div>
							</Table.TableCell>
						</Table.TableRow>
					{/each}
				</Table.TableBody>
			</Table.Table>
			<p class="mt-3 text-right text-sm text-muted-foreground">
				Total recebido: <span class="font-medium text-foreground">{formatUsd(total)}</span>
			</p>
		{/if}
	</Card.Content>
</Card.Root>

<FilePreviewDialog bind:open={viewOpen} bind:path={viewPath} title={viewTitle} fallbackFilename="invoice.pdf" />
<ConfirmDialog
	bind:open={deleteOpen}
	title="Excluir invoice?"
	description="A invoice e o PDF serão excluídos."
	onconfirm={confirmDelete}
/>
