<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/stores';
	import { toast } from 'svelte-sonner';
	import {
		ApiError,
		formatApiErrorMessage,
		listInvoices,
		listFiscalMonths,
		invoiceParsePreview,
		createInvoice,
		patchInvoiceFiscalMes,
		deleteInvoice,
		invoicePdfPath,
		downloadBlob,
		triggerDownload
	} from '$lib/api/client.js';
	import type { InvoiceEntry, InvoicePreview } from '$lib/api/types.js';
	import { formatFiscalMes, formatUsd, formatWithdrawDate } from '$lib/utils/format.js';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import FiscalMonthPicker from '$lib/components/FiscalMonthPicker.svelte';
	import FileDropZone from '$lib/components/FileDropZone.svelte';
	import UploadActions from '$lib/components/UploadActions.svelte';
	import UploadSteps from '$lib/components/UploadSteps.svelte';
	import UploadFiles from '$lib/components/UploadFiles.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import FilePreviewDialog from '$lib/components/FilePreviewDialog.svelte';
	import { Button } from '$lib/components/ui/button/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import * as Sheet from '$lib/components/ui/sheet/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Plus, Download, Trash2, Eye, Loader2, ArrowUpDown, FileText } from 'lucide-svelte';

	// ---------------------------------------------------------------------------
	// State
	// ---------------------------------------------------------------------------

	let items = $state<InvoiceEntry[]>([]);
	let months = $state<string[]>([]);
	let loading = $state(true);
	let filterMonth = $state('');

	// Upload sheet
	let uploadOpen = $state(false);
	let uploadFile = $state<File | null>(null);
	let uploadPreviewing = $state(false);
	let uploadPreview = $state<InvoicePreview | null>(null);
	let uploadSaving = $state(false);
	let uploadFiscalMes = $state('');
	let uploadCompany = $state('');
	let uploadNumber = $state('');
	let uploadDate = $state('');
	let uploadQuantity = $state('');
	let uploadUnitPrice = $state('');
	let uploadSubtotal = $state('');

	// The invoice's month may not exist as a fiscal month yet, so offer it too.
	const uploadMonths = $derived(
		[...new Set([...months, ...(uploadPreview?.fiscal_mes ? [uploadPreview.fiscal_mes] : [])])]
			.sort()
			.reverse()
	);
	const uploadValuesValid = $derived(
		Number(uploadQuantity) > 0 && Number(uploadUnitPrice) > 0 && Number(uploadSubtotal) > 0
	);

	// Detail sheet
	let detailOpen = $state(false);
	let detailItem = $state<InvoiceEntry | null>(null);

	// File preview
	let previewOpen = $state(false);
	let previewPath = $state<string | null>(null);
	let previewTitle = $state('Visualização');
	let previewFallback = $state('file');

	// Delete dialog
	let deleteDialogOpen = $state(false);
	let deleteTarget = $state<InvoiceEntry | null>(null);

	// Inline fiscal month edit
	let editingFmId = $state<number | null>(null);
	let editingFmValue = $state('');

	// Sorting
	let sortField = $state<string>('invoice_date');
	let sortAsc = $state(false);

	// ---------------------------------------------------------------------------
	// Lifecycle
	// ---------------------------------------------------------------------------

	onMount(async () => {
		const urlFm = $page.url.searchParams.get('fiscal_mes');
		if (urlFm) filterMonth = urlFm;
		await loadMonths();
	});

	async function loadMonths() {
		try {
			months = (await listFiscalMonths()).months;
		} catch {
			// non-critical
		}
	}

	async function loadItems() {
		loading = true;
		try {
			items = await listInvoices(filterMonth || undefined);
		} catch (e) {
			toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao carregar invoices');
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		void filterMonth;
		loadItems();
	});

	// ---------------------------------------------------------------------------
	// Sorting
	// ---------------------------------------------------------------------------

	function toggleSort(field: string) {
		if (sortField === field) {
			sortAsc = !sortAsc;
		} else {
			sortField = field;
			sortAsc = true;
		}
	}

	const sortedItems = $derived(() => {
		const arr = [...items];
		arr.sort((a, b) => {
			const av = (a as Record<string, unknown>)[sortField];
			const bv = (b as Record<string, unknown>)[sortField];
			const cmp =
				typeof av === 'number' && typeof bv === 'number'
					? av - bv
					: String(av ?? '').localeCompare(String(bv ?? ''), undefined, { numeric: true });
			return sortAsc ? cmp : -cmp;
		});
		return arr;
	});

	// ---------------------------------------------------------------------------
	// Upload flow
	// ---------------------------------------------------------------------------

	let uploadRevision = 0;

	function invalidateUpload() {
		uploadRevision += 1;
		uploadPreview = null;
	}

	function resetUpload() {
		invalidateUpload();
		uploadFile = null;
		uploadPreviewing = false;
		uploadSaving = false;
		uploadFiscalMes = '';
	}

	function openUpload() {
		resetUpload();
		uploadFiscalMes = filterMonth;
		uploadOpen = true;
	}

	async function handlePreview() {
		if (!uploadFile || uploadPreviewing || uploadSaving) return;
		const revision = uploadRevision;
		uploadPreviewing = true;
		try {
			const preview = await invoiceParsePreview(uploadFile);
			if (revision !== uploadRevision) return;
			uploadPreview = preview;
			uploadFiscalMes = preview.fiscal_mes ?? uploadFiscalMes;
			uploadCompany = preview.company ?? '';
			uploadNumber = preview.invoice_number ?? '';
			uploadDate = preview.invoice_date ?? '';
			uploadQuantity = String(preview.quantity ?? '');
			uploadUnitPrice = String(preview.unit_price_usd ?? '');
			uploadSubtotal = String(preview.subtotal_usd ?? '');
			if (preview.error) toast.warning('Não foi possível extrair os dados deste PDF. Preencha os campos.');
		} catch (e) {
			if (revision === uploadRevision) {
				toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao processar o documento');
			}
		} finally {
			if (revision === uploadRevision) uploadPreviewing = false;
		}
	}

	/** Subtotal = quantity × unit price, recomputed when either one is edited. */
	function recomputeSubtotal() {
		const value = Number(uploadQuantity) * Number(uploadUnitPrice);
		if (value > 0) uploadSubtotal = value.toFixed(2);
	}

	async function handleSave() {
		if (uploadPreviewing || uploadSaving) return;
		if (!uploadFile || !uploadPreview || !uploadFiscalMes || !uploadValuesValid) return;
		uploadSaving = true;
		try {
			await createInvoice(uploadFile, {
				fiscal_mes: uploadFiscalMes,
				quantity: Number(uploadQuantity),
				unit_price_usd: Number(uploadUnitPrice),
				subtotal_usd: Number(uploadSubtotal),
				company: uploadCompany.trim() || null,
				invoice_number: uploadNumber.trim() || null,
				invoice_date: uploadDate || null
			});
			toast.success('Invoice salva');
			uploadOpen = false;
			resetUpload();
			await Promise.all([loadItems(), loadMonths()]);
		} catch (e) {
			toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao salvar');
		} finally {
			uploadSaving = false;
		}
	}

	// ---------------------------------------------------------------------------
	// Detail and files
	// ---------------------------------------------------------------------------

	function openDetail(item: InvoiceEntry) {
		detailItem = item;
		detailOpen = true;
	}

	function previewPdf(id: number) {
		previewPath = invoicePdfPath(id);
		previewTitle = `Invoice #${id} PDF`;
		previewFallback = `invoice_${id}.pdf`;
		previewOpen = true;
	}

	async function downloadPdf(id: number) {
		try {
			const { blob, filename } = await downloadBlob(invoicePdfPath(id));
			triggerDownload(blob, filename ?? `invoice_${id}.pdf`);
		} catch (e) {
			toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao baixar');
		}
	}

	// ---------------------------------------------------------------------------
	// Inline fiscal month edit
	// ---------------------------------------------------------------------------

	function startEditFm(item: InvoiceEntry) {
		editingFmId = item.id;
		editingFmValue = item.fiscal_mes;
	}

	async function saveFm(id: number) {
		try {
			await patchInvoiceFiscalMes(id, editingFmValue);
			toast.success('Mês fiscal atualizado');
			editingFmId = null;
			await Promise.all([loadItems(), loadMonths()]);
		} catch (e) {
			toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao atualizar');
		}
	}

	// ---------------------------------------------------------------------------
	// Delete
	// ---------------------------------------------------------------------------

	function confirmDelete(item: InvoiceEntry) {
		deleteTarget = item;
		deleteDialogOpen = true;
	}

	async function handleDelete() {
		if (!deleteTarget) return;
		try {
			await deleteInvoice(deleteTarget.id);
			toast.success('Invoice excluída');
			deleteTarget = null;
			await loadItems();
		} catch (e) {
			toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : 'Falha ao excluir');
		}
	}
</script>

<div class="space-y-6">
	<PageHeader title="Invoices" description="Invoices em USD enviadas aos clientes.">
		{#snippet actions()}
			<Button onclick={openUpload}>
				<Plus class="h-4 w-4" />
				Enviar invoice
			</Button>
		{/snippet}
	</PageHeader>

	<!-- Filters -->
	<div class="flex flex-wrap items-end gap-3">
		<div class="space-y-1">
			<span class="text-xs font-medium text-muted-foreground">Mês fiscal</span>
			<FiscalMonthPicker bind:value={filterMonth} {months} />
		</div>
	</div>

	<!-- Table -->
	{#if loading}
		<div class="flex items-center justify-center py-12">
			<Loader2 class="h-6 w-6 animate-spin text-muted-foreground" />
		</div>
	{:else if items.length === 0}
		<Card.Root>
			<Card.Content class="py-12 text-center">
				<p class="text-muted-foreground">Nenhuma invoice encontrada.</p>
			</Card.Content>
		</Card.Root>
	{:else}
		<div class="rounded-lg border">
			<Table.Table>
				<Table.TableHeader>
					<Table.TableRow>
						{#each [
							{ key: 'invoice_date', label: 'Data' },
							{ key: 'company', label: 'Empresa' },
							{ key: 'quantity', label: 'Quantidade' },
							{ key: 'unit_price_usd', label: 'Preço cheio' },
							{ key: 'subtotal_usd', label: 'Subtotal' },
							{ key: 'fiscal_mes', label: 'Mês fiscal' }
						] as col}
							<Table.TableHead>
								<button
									class="flex items-center gap-1 hover:text-foreground transition-colors"
									onclick={() => toggleSort(col.key)}
								>
									{col.label}
									<ArrowUpDown class="h-3 w-3" />
								</button>
							</Table.TableHead>
						{/each}
						<Table.TableHead class="w-[100px]">Ações</Table.TableHead>
					</Table.TableRow>
				</Table.TableHeader>
				<Table.TableBody>
					{#each sortedItems() as item (item.id)}
						<Table.TableRow>
							<Table.TableCell class="tabular-nums">{formatWithdrawDate(item.invoice_date)}</Table.TableCell>
							<Table.TableCell>{item.company ?? '\u2014'}</Table.TableCell>
							<Table.TableCell class="tabular-nums">{item.quantity}</Table.TableCell>
							<Table.TableCell class="tabular-nums">{formatUsd(item.unit_price_usd)}</Table.TableCell>
							<Table.TableCell class="tabular-nums font-medium">{formatUsd(item.subtotal_usd)}</Table.TableCell>
							<Table.TableCell>
								{#if editingFmId === item.id}
									<div class="flex items-center gap-1">
										<Input
											type="text"
											bind:value={editingFmValue}
											placeholder="YYYY-MM"
											class="h-7 w-24 text-xs"
											onkeydown={(e: KeyboardEvent) => {
												if (e.key === 'Enter') saveFm(item.id);
												if (e.key === 'Escape') editingFmId = null;
											}}
										/>
										<Button variant="ghost" size="sm" class="h-7 px-2 text-xs" onclick={() => saveFm(item.id)}>
											OK
										</Button>
									</div>
								{:else}
									<button
										class="text-sm hover:underline"
										onclick={() => startEditFm(item)}
										title="Clique para editar o mês fiscal"
									>
										{formatFiscalMes(item.fiscal_mes)}
									</button>
								{/if}
							</Table.TableCell>
							<Table.TableCell>
								<div class="flex items-center gap-1">
									<Button variant="ghost" size="icon" class="h-7 w-7" onclick={() => openDetail(item)} title="Ver detalhes">
										<Eye class="h-3.5 w-3.5" />
									</Button>
									<Button variant="ghost" size="icon" class="h-7 w-7" onclick={() => downloadPdf(item.id)} title="Baixar PDF">
										<Download class="h-3.5 w-3.5" />
									</Button>
									<Button variant="ghost" size="icon" class="h-7 w-7 text-destructive-foreground" onclick={() => confirmDelete(item)} title="Excluir">
										<Trash2 class="h-3.5 w-3.5" />
									</Button>
								</div>
							</Table.TableCell>
						</Table.TableRow>
					{/each}
				</Table.TableBody>
			</Table.Table>
		</div>
	{/if}
</div>

<!-- Upload Sheet -->
<Sheet.Sheet bind:open={uploadOpen} onOpenChange={(o) => { if (!o) resetUpload(); }}>
	<Sheet.SheetContent side="right">
		<Sheet.SheetHeader>
			<Sheet.SheetTitle>Enviar invoice</Sheet.SheetTitle>
			<Sheet.SheetDescription>Selecione os arquivos, processe e revise os dados antes de salvar.</Sheet.SheetDescription>
			<UploadSteps ready={!!uploadPreview} />
		</Sheet.SheetHeader>
		<div class="min-h-0 flex-1 overflow-y-auto px-6 py-4 space-y-6">
			<UploadFiles ready={!!uploadPreview} count={uploadFile ? 1 : 0}>
				<div class="space-y-2">
					<span class="text-sm font-medium">PDF da invoice</span>
					<FileDropZone
						accept=".pdf,application/pdf"
						loading={uploadPreviewing || uploadSaving}
						bind:file={uploadFile}
						onchange={invalidateUpload}
						label="Arraste o PDF da invoice ou clique para escolher"
					/>
				</div>
			</UploadFiles>

			{#if uploadPreview}
				<Card.Root>
					<Card.Header class="pb-3">
						<Card.Title class="text-sm">Dados extraídos</Card.Title>
					</Card.Header>
					<Card.Content>
						<dl class="grid grid-cols-2 items-center gap-x-4 gap-y-2 text-sm">
							<dt class="text-muted-foreground"><label for="upload-company">Empresa (Bill To)</label></dt>
							<dd><Input id="upload-company" type="text" bind:value={uploadCompany} disabled={uploadSaving} /></dd>
							<dt class="text-muted-foreground"><label for="upload-quantity">Quantidade</label></dt>
							<dd><Input id="upload-quantity" type="number" min="0" step="any" bind:value={uploadQuantity} oninput={recomputeSubtotal} disabled={uploadSaving} /></dd>
							<dt class="text-muted-foreground"><label for="upload-unit-price">Preço cheio (USD)</label></dt>
							<dd><Input id="upload-unit-price" type="number" min="0" step="any" bind:value={uploadUnitPrice} oninput={recomputeSubtotal} disabled={uploadSaving} /></dd>
							<dt class="text-muted-foreground"><label for="upload-subtotal">Subtotal (USD)</label></dt>
							<dd><Input id="upload-subtotal" type="number" min="0" step="any" bind:value={uploadSubtotal} disabled={uploadSaving} /></dd>
							<dt class="text-muted-foreground"><label for="upload-date">Data</label></dt>
							<dd><Input id="upload-date" type="date" bind:value={uploadDate} disabled={uploadSaving} /></dd>
							<dt class="text-muted-foreground"><label for="upload-number">Número</label></dt>
							<dd><Input id="upload-number" type="text" bind:value={uploadNumber} disabled={uploadSaving} /></dd>
						</dl>
						<p class="mt-3 text-xs text-muted-foreground">O subtotal é a quantidade × preço cheio.</p>
					</Card.Content>
				</Card.Root>

				<div class="space-y-2">
					<span class="text-sm font-medium">Mês fiscal <span class="text-destructive-foreground">*</span></span>
					<FiscalMonthPicker bind:value={uploadFiscalMes} months={uploadMonths} />
				</div>
			{/if}
		</div>

		<UploadActions
			ready={!!uploadPreview}
			processing={uploadPreviewing}
			saving={uploadSaving}
			canProcess={!!uploadFile}
			canSave={!!uploadFiscalMes && uploadValuesValid}
			onprocess={handlePreview}
			onsave={handleSave}
			oncancel={() => { uploadOpen = false; resetUpload(); }}
		/>
	</Sheet.SheetContent>
</Sheet.Sheet>

<!-- Detail Sheet -->
<Sheet.Sheet bind:open={detailOpen}>
	<Sheet.SheetContent side="right" class="sm:max-w-2xl">
		<Sheet.SheetHeader>
			<Sheet.SheetTitle>Detalhes da invoice</Sheet.SheetTitle>
			{#if detailItem}
				<Sheet.SheetDescription>ID: {detailItem.id} &middot; {formatFiscalMes(detailItem.fiscal_mes)}</Sheet.SheetDescription>
			{/if}
		</Sheet.SheetHeader>
		{#if detailItem}
			<div class="flex-1 overflow-y-auto px-6 py-4 space-y-5">
				<Card.Root>
					<Card.Header class="pb-3">
						<div class="flex items-center justify-between">
							<div class="flex items-center gap-2">
								<FileText class="h-4 w-4 text-muted-foreground" />
								<Card.Title class="text-sm">Invoice</Card.Title>
							</div>
							<div class="flex items-center gap-1">
								<Button variant="outline" size="sm" class="h-7 text-xs" onclick={() => previewPdf(detailItem!.id)} title="Ver PDF">
									<Eye class="h-3.5 w-3.5" />
									Visualizar
								</Button>
								<Button variant="outline" size="sm" class="h-7 text-xs" onclick={() => downloadPdf(detailItem!.id)} title="Baixar PDF">
									<Download class="h-3.5 w-3.5" />
									PDF
								</Button>
							</div>
						</div>
					</Card.Header>
					<Card.Content>
						<dl class="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
							<dt class="text-muted-foreground">Empresa (Bill To)</dt>
							<dd>{detailItem.company ?? '\u2014'}</dd>
							<dt class="text-muted-foreground">Quantidade</dt>
							<dd class="tabular-nums">{detailItem.quantity}</dd>
							<dt class="text-muted-foreground">Preço cheio</dt>
							<dd class="tabular-nums">{formatUsd(detailItem.unit_price_usd)}</dd>
							<dt class="text-muted-foreground">Subtotal</dt>
							<dd class="tabular-nums font-medium">{formatUsd(detailItem.subtotal_usd)}</dd>
							<dt class="text-muted-foreground">Data</dt>
							<dd>{formatWithdrawDate(detailItem.invoice_date)}</dd>
							<dt class="text-muted-foreground">Número</dt>
							<dd class="font-mono text-xs">{detailItem.invoice_number ?? '\u2014'}</dd>
							<dt class="text-muted-foreground">Mês fiscal</dt>
							<dd>{formatFiscalMes(detailItem.fiscal_mes)}</dd>
							<dt class="text-muted-foreground">NF vinculada</dt>
							<dd>{detailItem.nf_id == null ? '\u2014' : `NF #${detailItem.nf_id}`}</dd>
							<dt class="text-muted-foreground">Criado em</dt>
							<dd class="text-xs">{detailItem.created_at}</dd>
						</dl>
					</Card.Content>
				</Card.Root>
			</div>
		{/if}
	</Sheet.SheetContent>
</Sheet.Sheet>

<!-- File preview -->
<FilePreviewDialog
	bind:open={previewOpen}
	bind:path={previewPath}
	title={previewTitle}
	fallbackFilename={previewFallback}
/>

<!-- Delete confirmation -->
<ConfirmDialog
	bind:open={deleteDialogOpen}
	title="Excluir invoice"
	description="A invoice e o PDF serão excluídos."
	onconfirm={handleDelete}
/>
