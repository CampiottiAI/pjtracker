<script lang="ts">
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import {
		ApiError,
		formatApiErrorMessage,
		financiamentoParsePreview,
		createFinanciamentoAmortizacao,
		listFinanciamento,
		deleteFinanciamentoAmortizacao,
		addFinanciamentoDocumentos,
		financiamentoDocumentPath
	} from '$lib/api/client.js';
	import type {
		FinanciamentoAmortizacao,
		FinanciamentoDocType,
		FinanciamentoDocumento,
		FinanciamentoPreview,
		FinanciamentoPreviewDocument,
		FinanciamentoTipo
	} from '$lib/api/types.js';
	import { formatBrl, formatWithdrawDate } from '$lib/utils/format.js';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import FileDropZone from '$lib/components/FileDropZone.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import FilePreviewDialog from '$lib/components/FilePreviewDialog.svelte';
	import { Button } from '$lib/components/ui/button/index.js';
	import * as Card from '$lib/components/ui/card/index.js';
	import * as Table from '$lib/components/ui/table/index.js';
	import * as Dialog from '$lib/components/ui/dialog/index.js';
	import { Input } from '$lib/components/ui/input/index.js';
	import { Trash2, FileText, Loader2, Plus, X } from 'lucide-svelte';

	const DOC_TYPE_LABEL: Record<FinanciamentoDocType, string> = {
		boleto: 'Boleto',
		comprovante: 'Comprovante',
		outro: 'Outro'
	};
	const TIPO_LABEL: Record<FinanciamentoTipo, string> = {
		reducao_prazo: 'Redução de prazo',
		reducao_parcela: 'Redução de parcela'
	};
	const selectClass =
		'h-9 rounded-md border border-input bg-transparent px-2 text-sm text-foreground';

	let items = $state<FinanciamentoAmortizacao[]>([]);
	let total = $state(0);
	let loading = $state(true);

	let files = $state<File[]>([]);
	let previewing = $state(false);
	let saving = $state(false);
	let preview = $state<FinanciamentoPreview | null>(null);
	let docTypes = $state<FinanciamentoDocType[]>([]);
	let paymentDate = $state('');
	let value = $state('');
	let tipo = $state<FinanciamentoTipo | ''>('');

	let deleteTarget = $state<FinanciamentoAmortizacao | null>(null);
	let deleteOpen = $state(false);
	let viewOpen = $state(false);
	let viewPath = $state<string | null>(null);
	let viewTitle = $state('');

	// Add documents to an existing amortização (value is not touched).
	let addInput: HTMLInputElement | undefined = $state();
	let addTarget = $state<FinanciamentoAmortizacao | null>(null);
	let addFiles = $state<File[]>([]);
	let addDocs = $state<FinanciamentoPreviewDocument[]>([]);
	let addDocTypes = $state<FinanciamentoDocType[]>([]);
	let addOpen = $state(false);
	let addBusy = $state(false);

	const MAX_SIDE = 1600;

	/** Downscale large photos before parse-preview (lighter upload + faster LLM). Saved files stay original. */
	async function shrinkForPreview(f: File): Promise<File> {
		if (!f.type.startsWith('image/') || f.size < 500_000) return f;
		try {
			const bmp = await createImageBitmap(f);
			const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
			const canvas = document.createElement('canvas');
			canvas.width = Math.round(bmp.width * scale);
			canvas.height = Math.round(bmp.height * scale);
			canvas.getContext('2d')?.drawImage(bmp, 0, 0, canvas.width, canvas.height);
			bmp.close();
			const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, 'image/jpeg', 0.85));
			if (!blob || blob.size >= f.size) return f;
			return new File([blob], f.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' });
		} catch {
			return f;
		}
	}

	async function parsePreview(selected: File[]): Promise<FinanciamentoPreview> {
		const p = await financiamentoParsePreview(await Promise.all(selected.map(shrinkForPreview)));
		// Show the original names (shrunk copies are renamed to .jpg).
		return { ...p, documents: p.documents.map((d, i) => ({ ...d, filename: selected[i].name })) };
	}

	function showError(e: unknown, fallback: string) {
		toast.error(e instanceof ApiError ? formatApiErrorMessage(e.body) : fallback);
	}

	async function load() {
		try {
			const r = await listFinanciamento();
			items = r.items;
			total = r.total;
		} catch (e) {
			showError(e, 'Falha ao carregar amortizações');
		} finally {
			loading = false;
		}
	}

	onMount(load);

	function resetUpload() {
		files = [];
		preview = null;
		docTypes = [];
		paymentDate = '';
		value = '';
		tipo = '';
	}

	/** Parse only the newly added files and append them. Date/value/tipo are filled once (first time they are
	 * found) and never summed or overwritten, so extra documents of the same payment don't change the value. */
	async function analyze(added: File[]) {
		if (added.length === 0) return;
		previewing = true;
		try {
			const p = await parsePreview(added);
			preview = {
				documents: [...(preview?.documents ?? []), ...p.documents],
				suggested: preview?.suggested ?? p.suggested
			};
			docTypes = [...docTypes, ...p.documents.map((d) => d.doc_type)];
			if (!paymentDate) paymentDate = p.suggested.payment_date ?? '';
			if (!value && p.suggested.value != null) value = String(p.suggested.value);
			if (!tipo) tipo = p.suggested.tipo_amortizacao ?? '';
		} catch (e) {
			files = files.slice(0, files.length - added.length);
			showError(e, 'Falha ao analisar documentos');
		} finally {
			previewing = false;
		}
	}

	function removePending(i: number) {
		files = files.filter((_, j) => j !== i);
		docTypes = docTypes.filter((_, j) => j !== i);
		if (!preview) return;
		preview = { ...preview, documents: preview.documents.filter((_, j) => j !== i) };
		if (files.length === 0) resetUpload();
	}

	function startAdd(item: FinanciamentoAmortizacao) {
		addTarget = item;
		addInput?.click();
	}

	async function analyzeAdd(e: Event) {
		const input = e.target as HTMLInputElement;
		const selected = Array.from(input.files ?? []);
		input.value = '';
		if (!addTarget || selected.length === 0) return;
		addBusy = true;
		try {
			const p = await parsePreview(selected);
			addFiles = selected;
			addDocs = p.documents;
			addDocTypes = p.documents.map((d) => d.doc_type);
			addOpen = true;
		} catch (err) {
			showError(err, 'Falha ao analisar documentos');
		} finally {
			addBusy = false;
		}
	}

	async function confirmAdd() {
		if (!addTarget) return;
		addBusy = true;
		try {
			await addFinanciamentoDocumentos(addTarget.id, addFiles, addDocTypes);
			toast.success('Documentos adicionados');
			addOpen = false;
			await load();
		} catch (e) {
			showError(e, 'Falha ao adicionar documentos');
		} finally {
			addBusy = false;
		}
	}

	async function save() {
		const amount = Number(value);
		if (!paymentDate || !(amount > 0)) {
			toast.error('Informe a data e um valor maior que zero');
			return;
		}
		saving = true;
		try {
			await createFinanciamentoAmortizacao(files, {
				payment_date: paymentDate,
				value: amount,
				tipo_amortizacao: tipo || null,
				doc_types: docTypes
			});
			toast.success('Amortização salva');
			resetUpload();
			await load();
		} catch (e) {
			showError(e, 'Falha ao salvar amortização');
		} finally {
			saving = false;
		}
	}

	function openDoc(item: FinanciamentoAmortizacao, doc: FinanciamentoDocumento) {
		viewTitle = `${DOC_TYPE_LABEL[doc.doc_type]} — ${doc.filename}`;
		viewPath = financiamentoDocumentPath(item.id, doc.id);
		viewOpen = true;
	}

	async function confirmDelete() {
		if (!deleteTarget) return;
		try {
			await deleteFinanciamentoAmortizacao(deleteTarget.id);
			toast.success('Amortização excluída');
			await load();
		} catch (e) {
			showError(e, 'Falha ao excluir amortização');
		}
	}
</script>

<PageHeader
	title="Financiamento"
	description="Amortizações do financiamento da casa: boletos, comprovantes e outros documentos."
/>

<div class="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
	<Card.Root>
		<Card.Header>
			<Card.Title class="text-base">Nova amortização</Card.Title>
		</Card.Header>
		<Card.Content class="space-y-4">
			<FileDropZone
				multiple
				append
				accept=".pdf,.jpg,.jpeg,.png,.webp"
				loading={previewing}
				bind:files
				label="Arraste boleto, comprovante e outros documentos (PDF ou imagem)"
				onchange={analyze}
			/>

			{#if preview}
				<Table.Table>
					<Table.TableHeader>
						<Table.TableRow>
							<Table.TableHead>Arquivo</Table.TableHead>
							<Table.TableHead>Tipo</Table.TableHead>
							<Table.TableHead>Data</Table.TableHead>
							<Table.TableHead class="text-right">Valor</Table.TableHead>
							<Table.TableHead></Table.TableHead>
						</Table.TableRow>
					</Table.TableHeader>
					<Table.TableBody>
						{#each preview.documents as doc, i}
							<Table.TableRow>
								<Table.TableCell class="max-w-48 truncate">
									{doc.filename}
									{#if doc.error}
										<span class="block text-xs text-destructive-foreground">Falha na extração</span>
									{/if}
								</Table.TableCell>
								<Table.TableCell>
									<select class={selectClass} bind:value={docTypes[i]}>
										{#each Object.entries(DOC_TYPE_LABEL) as [key, label]}
											<option value={key}>{label}</option>
										{/each}
									</select>
								</Table.TableCell>
								<Table.TableCell>{formatWithdrawDate(doc.date)}</Table.TableCell>
								<Table.TableCell class="text-right">{formatBrl(doc.value)}</Table.TableCell>
								<Table.TableCell class="text-right">
									<Button
										variant="ghost"
										size="sm"
										aria-label="Remover arquivo"
										disabled={previewing || saving}
										onclick={() => removePending(i)}
									>
										<X class="h-4 w-4" />
									</Button>
								</Table.TableCell>
							</Table.TableRow>
						{/each}
					</Table.TableBody>
				</Table.Table>
				<p class="text-xs text-muted-foreground">
					Todos os arquivos formam uma única amortização: o valor abaixo é contado uma vez, não somado por
					documento.
				</p>

				<div class="grid gap-3 sm:grid-cols-3">
					<label class="space-y-1 text-sm">
						<span class="text-muted-foreground">Data do pagamento</span>
						<Input type="date" bind:value={paymentDate} />
					</label>
					<label class="space-y-1 text-sm">
						<span class="text-muted-foreground">Valor (R$)</span>
						<Input type="number" step="0.01" min="0" bind:value />
					</label>
					<label class="space-y-1 text-sm">
						<span class="text-muted-foreground">Tipo de amortização</span>
						<select class="{selectClass} w-full" bind:value={tipo}>
							<option value="">Não informado</option>
							{#each Object.entries(TIPO_LABEL) as [key, label]}
								<option value={key}>{label}</option>
							{/each}
						</select>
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

	<Card.Root>
		<Card.Header>
			<Card.Title class="text-base">Total amortizado</Card.Title>
		</Card.Header>
		<Card.Content>
			<p class="text-2xl font-semibold">{formatBrl(total)}</p>
			<p class="text-xs text-muted-foreground mt-1">{items.length} amortização(ões)</p>
		</Card.Content>
	</Card.Root>
</div>

<Card.Root class="mt-6">
	<Card.Header>
		<Card.Title class="text-base">Histórico</Card.Title>
	</Card.Header>
	<Card.Content>
		{#if loading}
			<Loader2 class="h-5 w-5 animate-spin text-muted-foreground" />
		{:else if items.length === 0}
			<p class="text-sm text-muted-foreground">Nenhuma amortização registrada.</p>
		{:else}
			<Table.Table>
				<Table.TableHeader>
					<Table.TableRow>
						<Table.TableHead>Data</Table.TableHead>
						<Table.TableHead class="text-right">Valor</Table.TableHead>
						<Table.TableHead>Tipo</Table.TableHead>
						<Table.TableHead>Documentos</Table.TableHead>
						<Table.TableHead></Table.TableHead>
					</Table.TableRow>
				</Table.TableHeader>
				<Table.TableBody>
					{#each items as item (item.id)}
						<Table.TableRow>
							<Table.TableCell>{formatWithdrawDate(item.payment_date)}</Table.TableCell>
							<Table.TableCell class="text-right">{formatBrl(item.value)}</Table.TableCell>
							<Table.TableCell>{item.tipo ? TIPO_LABEL[item.tipo] : '—'}</Table.TableCell>
							<Table.TableCell>
								<div class="flex flex-wrap gap-1">
									{#each item.documents as doc (doc.id)}
										<Button variant="outline" size="sm" onclick={() => openDoc(item, doc)} title={doc.filename}>
											<FileText class="h-3.5 w-3.5" />
											{DOC_TYPE_LABEL[doc.doc_type]}
										</Button>
									{/each}
									<Button
										variant="ghost"
										size="sm"
										aria-label="Adicionar documentos"
										title="Adicionar documentos (o valor não muda)"
										disabled={addBusy}
										onclick={() => startAdd(item)}
									>
										{#if addBusy && addTarget?.id === item.id && !addOpen}
											<Loader2 class="h-3.5 w-3.5 animate-spin" />
										{:else}
											<Plus class="h-3.5 w-3.5" />
										{/if}
									</Button>
								</div>
							</Table.TableCell>
							<Table.TableCell class="text-right">
								<Button
									variant="ghost"
									size="sm"
									aria-label="Excluir amortização"
									onclick={() => {
										deleteTarget = item;
										deleteOpen = true;
									}}
								>
									<Trash2 class="h-4 w-4" />
								</Button>
							</Table.TableCell>
						</Table.TableRow>
					{/each}
				</Table.TableBody>
			</Table.Table>
		{/if}
	</Card.Content>
</Card.Root>

<input
	bind:this={addInput}
	type="file"
	multiple
	accept=".pdf,.jpg,.jpeg,.png,.webp"
	class="sr-only"
	onchange={analyzeAdd}
/>

<Dialog.Root bind:open={addOpen}>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Adicionar documentos</Dialog.Title>
			<Dialog.Description>
				{#if addTarget}
					Amortização de {formatWithdrawDate(addTarget.payment_date)} — {formatBrl(addTarget.value)}. O valor
					não muda.
				{/if}
			</Dialog.Description>
		</Dialog.Header>
		<Table.Table>
			<Table.TableBody>
				{#each addDocs as doc, i}
					<Table.TableRow>
						<Table.TableCell class="max-w-48 truncate">
							{doc.filename}
							{#if doc.error}
								<span class="block text-xs text-destructive-foreground">Falha na extração</span>
							{/if}
						</Table.TableCell>
						<Table.TableCell>
							<select class={selectClass} bind:value={addDocTypes[i]}>
								{#each Object.entries(DOC_TYPE_LABEL) as [key, label]}
									<option value={key}>{label}</option>
								{/each}
							</select>
						</Table.TableCell>
					</Table.TableRow>
				{/each}
			</Table.TableBody>
		</Table.Table>
		<Dialog.Footer>
			<Button variant="outline" onclick={() => (addOpen = false)} disabled={addBusy}>Cancelar</Button>
			<Button onclick={confirmAdd} disabled={addBusy}>
				{#if addBusy}<Loader2 class="h-4 w-4 animate-spin" />{/if}
				Adicionar
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>

<FilePreviewDialog bind:open={viewOpen} bind:path={viewPath} title={viewTitle} />
<ConfirmDialog
	bind:open={deleteOpen}
	title="Excluir amortização?"
	description="A amortização e todos os seus documentos serão excluídos."
	onconfirm={confirmDelete}
/>
