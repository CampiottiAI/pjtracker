import type {
	FastApiErrorBody,
	HealthResponse,
	ReadyResponse,
	NfEntry,
	NfPreview,
	NfImage,
	BoletoEntry,
	BoletoLikeFieldsPatch,
	BoletoPreview,
	DarfEntry,
	DarfPreview,
	IrpjCsllEntry,
	IrpjCsllPreview,
	ReceiptPreview,
	ExtratoEntry,
	ExtratoPreview,
	FiscalMonthsResponse,
	CreateFiscalMonthResponse,
	CompletenessResponse,
	NfSeriesResponse,
	WithdrawEntry,
	WithdrawListResponse,
	CreateWithdrawPayload,
	PatchWithdrawPayload,
	CasaPerson,
	CasaFixedBill,
	CasaExpenseItem,
	CasaSplitPayload,
	CasaWorkspaceResponse,
	CasaSummary,
	CasaComputeSplitPayload,
	FluxoResponse,
	FluxoSeriesResponse,
	Car,
	MaintenanceRecord,
	MaintenancePreview,
	MaintenanceAttachment,
	FinanciamentoPreview,
	FinanciamentoAmortizacao,
	FinanciamentoListResponse,
	FinanciamentoDocType,
	FinanciamentoTipo,
	InvoicePreview,
	InvoiceEntry,
	CreateInvoicePayload
} from './types';

/**
 * Base URL for API calls, without trailing slash.
 * - Set `PUBLIC_API_BASE_URL` in `.env` (e.g. `http://127.0.0.1:8000/api/v1` for direct calls).
 * - If unset, defaults to `/api/v1` (same-origin; use Vite dev proxy — see `vite.config.ts`).
 */
export function getApiBaseUrl(): string {
	const raw = import.meta.env.PUBLIC_API_BASE_URL;
	const base = typeof raw === 'string' ? raw.trim() : '';
	if (base) return base.replace(/\/$/, '');
	return '/api/v1';
}

function joinUrl(path: string): string {
	const base = getApiBaseUrl();
	const p = path.startsWith('/') ? path : `/${path}`;
	return `${base}${p}`;
}

export class ApiError extends Error {
	readonly status: number;
	readonly body: unknown;

	constructor(status: number, body: unknown, message?: string) {
		super(message ?? `HTTP ${status}`);
		this.name = 'ApiError';
		this.status = status;
		this.body = body;
	}
}

/** Human-readable message from FastAPI JSON or fallback. */
export function formatApiErrorMessage(body: unknown): string {
	if (body === null || body === undefined) return 'Request failed';
	if (typeof body === 'string') return body;
	if (typeof body === 'object' && body !== null && 'detail' in body) {
		const d = (body as FastApiErrorBody).detail;
		if (typeof d === 'string') return d;
		if (d && typeof d === 'object' && !Array.isArray(d) && 'detail' in d) {
			const inner = (d as { detail?: unknown }).detail;
			if (typeof inner === 'string') return inner;
		}
		if (Array.isArray(d) && d.length > 0 && typeof d[0] === 'object' && d[0] !== null) {
			const first = d[0] as { msg?: string };
			if (typeof first.msg === 'string') return first.msg;
		}
	}
	try {
		return JSON.stringify(body);
	} catch {
		return 'Request failed';
	}
}

async function parseJsonBody(response: Response): Promise<unknown> {
	const text = await response.text();
	if (!text) return null;
	try {
		return JSON.parse(text) as unknown;
	} catch {
		return text;
	}
}

/** JSON request (GET/POST with JSON body, PATCH, etc.). */
export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
	const url = joinUrl(path);
	const response = await fetch(url, {
		...init,
		headers: {
			Accept: 'application/json',
			...(init?.headers as Record<string, string> | undefined)
		}
	});
	const body = await parseJsonBody(response);
	if (!response.ok) {
		throw new ApiError(response.status, body, formatApiErrorMessage(body));
	}
	return body as T;
}

/** Multipart upload (parse-preview, create with files). */
export async function apiForm<T>(path: string, form: FormData, method = 'POST'): Promise<T> {
	const url = joinUrl(path);
	const response = await fetch(url, { method, body: form });
	const parsed = await parseJsonBody(response);
	if (!response.ok) {
		throw new ApiError(response.status, parsed, formatApiErrorMessage(parsed));
	}
	return parsed as T;
}

/** Binary download (PDF, images, plain text). Returns blob + optional filename from Content-Disposition. */
export async function downloadBlob(
	path: string,
	init?: RequestInit
): Promise<{ blob: Blob; filename?: string }> {
	const url = joinUrl(path);
	const response = await fetch(url, init);
	if (!response.ok) {
		const parsed = await parseJsonBody(response);
		throw new ApiError(response.status, parsed, formatApiErrorMessage(parsed));
	}
	const blob = await response.blob();
	const cd = response.headers.get('content-disposition');
	let filename: string | undefined;
	if (cd) {
		const m = /filename\*?=(?:UTF-8'')?["']?([^";\n]+)/i.exec(cd);
		if (m?.[1]) filename = decodeURIComponent(m[1].replace(/["']/g, ''));
	}
	return { blob, filename };
}

/** Trigger browser download of a blob (client-only). */
export function triggerDownload(blob: Blob, filename?: string): void {
	const url = URL.createObjectURL(blob);
	const a = document.createElement('a');
	a.href = url;
	if (filename) a.download = filename;
	a.click();
	URL.revokeObjectURL(url);
}

export async function getHealth(): Promise<HealthResponse> {
	return apiJson<HealthResponse>('/health');
}

export async function getReady(): Promise<ReadyResponse> {
	return apiJson<ReadyResponse>('/ready');
}

export async function downloadBackup(): Promise<{ blob: Blob; filename?: string }> {
	return downloadBlob('/backups/download', { method: 'POST' });
}

// ---------------------------------------------------------------------------
// NFs
// ---------------------------------------------------------------------------

export async function nfParsePreview(file: File): Promise<NfPreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<NfPreview>('/nfs/parse-preview', form);
}

export async function createNf(file: File, fiscalMes: string, images?: File[], spread?: number, invoiceId?: number | null): Promise<NfEntry> {
	const form = new FormData();
	form.append('file', file);
	form.append('fiscal_mes', fiscalMes);
	if (spread !== undefined) form.append('spread', String(spread));
	if (invoiceId != null) form.append('invoice_id', String(invoiceId));
	if (images) images.forEach((img) => form.append('images', img));
	return apiForm<NfEntry>('/nfs', form);
}

export async function listNfs(params?: {
	fiscal_mes?: string;
	date_from?: string;
	date_to?: string;
}): Promise<NfEntry[]> {
	const qs = new URLSearchParams();
	if (params?.fiscal_mes) qs.set('fiscal_mes', params.fiscal_mes);
	if (params?.date_from) qs.set('date_from', params.date_from);
	if (params?.date_to) qs.set('date_to', params.date_to);
	const q = qs.toString();
	return apiJson<NfEntry[]>(`/nfs${q ? `?${q}` : ''}`);
}

export async function getNf(id: number): Promise<NfEntry> {
	return apiJson<NfEntry>(`/nfs/${id}`);
}

export async function patchNfFiscalMes(id: number, fiscalMes: string | null): Promise<NfEntry> {
	return apiJson<NfEntry>(`/nfs/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function patchNfSpread(id: number, spread: number): Promise<NfEntry> {
	return apiJson<NfEntry>(`/nfs/${id}/spread`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ spread })
	});
}

export async function patchNfInvoice(id: number, invoiceId: number | null): Promise<NfEntry> {
	return apiJson<NfEntry>(`/nfs/${id}/invoice`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ invoice_id: invoiceId })
	});
}

export async function deleteNf(id: number): Promise<void> {
	await apiJson(`/nfs/${id}`, { method: 'DELETE' });
}

export async function getNfImages(nfId: number): Promise<NfImage[]> {
	return apiJson<NfImage[]>(`/nfs/${nfId}/images`);
}

export async function updateNfPdf(id: number, file: File): Promise<NfEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<NfEntry>(`/nfs/${id}/pdf`, form, 'PUT');
}

export async function addNfImages(nfId: number, images: File[]): Promise<NfImage[]> {
	const form = new FormData();
	images.forEach((img) => form.append('images', img));
	return apiForm<NfImage[]>(`/nfs/${nfId}/images`, form);
}

export async function deleteNfImage(nfId: number, imageId: number): Promise<void> {
	await apiJson(`/nfs/${nfId}/images/${imageId}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Boletos
// ---------------------------------------------------------------------------

export async function boletoParsePreview(file: File): Promise<BoletoPreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<BoletoPreview>('/boletos/parse-preview', form);
}

export async function receiptParsePreview(file: File): Promise<ReceiptPreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<ReceiptPreview>('/receipts/parse-preview', form);
}

export async function createBoleto(
	file: File,
	fiscalMes: string,
	receipt?: File,
	receiptDate?: string,
	receiptTime?: string,
	_supplementaryPdf?: File
): Promise<BoletoEntry> {
	const form = new FormData();
	form.append('file', file);
	form.append('fiscal_mes', fiscalMes);
	if (receipt) form.append('receipt', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	return apiForm<BoletoEntry>('/boletos', form);
}

export async function listBoletos(fiscalMes?: string): Promise<BoletoEntry[]> {
	const q = fiscalMes ? `?fiscal_mes=${fiscalMes}` : '';
	return apiJson<BoletoEntry[]>(`/boletos${q}`);
}

export async function getBoleto(id: number): Promise<BoletoEntry> {
	return apiJson<BoletoEntry>(`/boletos/${id}`);
}

export async function patchBoletoFiscalMes(
	id: number,
	fiscalMes: string | null
): Promise<BoletoEntry> {
	return apiJson<BoletoEntry>(`/boletos/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function patchBoletoFields(
	id: number,
	payload: BoletoLikeFieldsPatch
): Promise<BoletoEntry> {
	return apiJson<BoletoEntry>(`/boletos/${id}/fields`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function updateBoletoPdf(id: number, file: File): Promise<BoletoEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<BoletoEntry>(`/boletos/${id}/pdf`, form, 'PUT');
}

export async function updateBoletoReceipt(
	id: number,
	receipt: File,
	receiptDate?: string,
	receiptTime?: string
): Promise<BoletoEntry> {
	const form = new FormData();
	form.append('receipt', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	return apiForm<BoletoEntry>(`/boletos/${id}/receipt`, form, 'PUT');
}

export async function reprocessBoleto(id: number): Promise<BoletoEntry> {
	return apiJson<BoletoEntry>(`/boletos/${id}/reprocess`, { method: 'POST' });
}

export async function deleteBoleto(id: number): Promise<void> {
	await apiJson(`/boletos/${id}`, { method: 'DELETE' });
}

export async function getBoletoBarcodeDiff(id: number): Promise<string> {
	const { blob } = await downloadBlob(`/boletos/${id}/barcode-diff`);
	return blob.text();
}

// ---------------------------------------------------------------------------
// DARFs
// ---------------------------------------------------------------------------

export async function darfParsePreview(file: File): Promise<DarfPreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<DarfPreview>('/darfs/parse-preview', form);
}

export async function createDarf(
	file: File,
	fiscalMes: string,
	receipt?: File,
	receiptDate?: string,
	receiptTime?: string,
	_supplementaryPdf?: File
): Promise<DarfEntry> {
	const form = new FormData();
	form.append('file', file);
	form.append('fiscal_mes', fiscalMes);
	if (receipt) form.append('receipt', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	return apiForm<DarfEntry>('/darfs', form);
}

export async function listDarfs(fiscalMes?: string): Promise<DarfEntry[]> {
	const q = fiscalMes ? `?fiscal_mes=${fiscalMes}` : '';
	return apiJson<DarfEntry[]>(`/darfs${q}`);
}

export async function getDarf(id: number): Promise<DarfEntry> {
	return apiJson<DarfEntry>(`/darfs/${id}`);
}

export async function patchDarfFiscalMes(
	id: number,
	fiscalMes: string | null
): Promise<DarfEntry> {
	return apiJson<DarfEntry>(`/darfs/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function patchDarfFields(
	id: number,
	payload: BoletoLikeFieldsPatch
): Promise<DarfEntry> {
	return apiJson<DarfEntry>(`/darfs/${id}/fields`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function updateDarfPdf(id: number, file: File): Promise<DarfEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<DarfEntry>(`/darfs/${id}/pdf`, form, 'PUT');
}

export async function updateDarfReceipt(
	id: number,
	receipt: File,
	receiptDate?: string,
	receiptTime?: string
): Promise<DarfEntry> {
	const form = new FormData();
	form.append('receipt', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	return apiForm<DarfEntry>(`/darfs/${id}/receipt`, form, 'PUT');
}

export async function deleteDarf(id: number): Promise<void> {
	await apiJson(`/darfs/${id}`, { method: 'DELETE' });
}

export async function getDarfBarcodeDiff(id: number): Promise<string> {
	const { blob } = await downloadBlob(`/darfs/${id}/barcode-diff`);
	return blob.text();
}

// ---------------------------------------------------------------------------
// IRPJ/CSLL
// ---------------------------------------------------------------------------

export async function irpjCsllParsePreview(file: File): Promise<IrpjCsllPreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<IrpjCsllPreview>('/irpj-csll/parse-preview', form);
}

export async function createIrpjCsll(
	file: File,
	fiscalMes: string,
	receipt?: File,
	receiptDate?: string,
	receiptTime?: string,
	attachmentPdf?: File
): Promise<IrpjCsllEntry> {
	const form = new FormData();
	form.append('file', file);
	form.append('fiscal_mes', fiscalMes);
	if (receipt) form.append('receipt', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	if (attachmentPdf) form.append('attachment_pdf', attachmentPdf);
	return apiForm<IrpjCsllEntry>('/irpj-csll', form);
}

export async function updateIrpjCsllAttachmentPdf(
	id: number,
	file: File
): Promise<IrpjCsllEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<IrpjCsllEntry>(`/irpj-csll/${id}/attachment-pdf`, form, 'PUT');
}

export async function deleteIrpjCsllAttachmentPdf(id: number): Promise<void> {
	await apiJson(`/irpj-csll/${id}/attachment-pdf`, { method: 'DELETE' });
}

export async function listIrpjCsll(fiscalMes?: string): Promise<IrpjCsllEntry[]> {
	const q = fiscalMes ? `?fiscal_mes=${fiscalMes}` : '';
	return apiJson<IrpjCsllEntry[]>(`/irpj-csll${q}`);
}

export async function getIrpjCsll(id: number): Promise<IrpjCsllEntry> {
	return apiJson<IrpjCsllEntry>(`/irpj-csll/${id}`);
}

export async function patchIrpjCsllFiscalMes(
	id: number,
	fiscalMes: string | null
): Promise<IrpjCsllEntry> {
	return apiJson<IrpjCsllEntry>(`/irpj-csll/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function patchIrpjCsllFields(
	id: number,
	payload: BoletoLikeFieldsPatch
): Promise<IrpjCsllEntry> {
	return apiJson<IrpjCsllEntry>(`/irpj-csll/${id}/fields`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function updateIrpjCsllPdf(id: number, file: File): Promise<IrpjCsllEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<IrpjCsllEntry>(`/irpj-csll/${id}/pdf`, form, 'PUT');
}

export async function updateIrpjCsllReceipt(
	id: number,
	receipt: File,
	receiptDate?: string,
	receiptTime?: string
): Promise<IrpjCsllEntry> {
	const form = new FormData();
	form.append('file', receipt);
	if (receiptDate) form.append('receipt_date', receiptDate);
	if (receiptTime) form.append('receipt_time', receiptTime);
	return apiForm<IrpjCsllEntry>(`/irpj-csll/${id}/receipt`, form, 'PUT');
}

export async function deleteIrpjCsll(id: number): Promise<void> {
	await apiJson(`/irpj-csll/${id}`, { method: 'DELETE' });
}

export async function getIrpjCsllBarcodeDiff(id: number): Promise<string> {
	const { blob } = await downloadBlob(`/irpj-csll/${id}/barcode-diff`);
	return blob.text();
}

// ---------------------------------------------------------------------------
// Extratos
// ---------------------------------------------------------------------------

export async function extratoParsePreview(
	extrato: File,
	caixinha?: File,
	higlobe?: File
): Promise<ExtratoPreview> {
	const form = new FormData();
	form.append('extrato', extrato);
	if (caixinha) form.append('caixinha', caixinha);
	if (higlobe) form.append('higlobe', higlobe);
	return apiForm<ExtratoPreview>('/extratos/parse-preview', form);
}

export async function createExtrato(
	extrato: File,
	fiscalMes: string,
	caixinha?: File,
	higlobe?: File
): Promise<ExtratoEntry> {
	const form = new FormData();
	form.append('extrato', extrato);
	form.append('fiscal_mes', fiscalMes);
	if (caixinha) form.append('caixinha', caixinha);
	if (higlobe) form.append('higlobe', higlobe);
	return apiForm<ExtratoEntry>('/extratos', form);
}

export async function listExtratos(fiscalMes?: string): Promise<ExtratoEntry[]> {
	const q = fiscalMes ? `?fiscal_mes=${fiscalMes}` : '';
	return apiJson<ExtratoEntry[]>(`/extratos${q}`);
}

export async function getExtrato(id: number): Promise<ExtratoEntry> {
	return apiJson<ExtratoEntry>(`/extratos/${id}`);
}

export async function patchExtratoFiscalMes(
	id: number,
	fiscalMes: string | null
): Promise<ExtratoEntry> {
	return apiJson<ExtratoEntry>(`/extratos/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function deleteExtrato(id: number): Promise<void> {
	await apiJson(`/extratos/${id}`, { method: 'DELETE' });
}

export async function updateExtratoPdf(id: number, file: File): Promise<ExtratoEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<ExtratoEntry>(`/extratos/${id}/extrato-pdf`, form, 'PUT');
}

export async function updateCaixinhaPdf(id: number, file: File): Promise<ExtratoEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<ExtratoEntry>(`/extratos/${id}/caixinha`, form, 'PUT');
}

export async function deleteCaixinha(id: number): Promise<void> {
	await apiJson(`/extratos/${id}/caixinha`, { method: 'DELETE' });
}

export async function updateHiglobePdf(id: number, file: File): Promise<ExtratoEntry> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<ExtratoEntry>(`/extratos/${id}/higlobe`, form, 'PUT');
}

export async function deleteHiglobe(id: number): Promise<void> {
	await apiJson(`/extratos/${id}/higlobe`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Fiscal months
// ---------------------------------------------------------------------------

export async function listFiscalMonths(): Promise<FiscalMonthsResponse> {
	return apiJson<FiscalMonthsResponse>('/fiscal-months');
}

export async function createFiscalMonth(fiscalMes: string): Promise<CreateFiscalMonthResponse> {
	return apiJson<CreateFiscalMonthResponse>('/fiscal-months', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function getCompleteness(fiscalMes: string): Promise<CompletenessResponse> {
	return apiJson<CompletenessResponse>(`/fiscal-months/${fiscalMes}/completeness`);
}

export async function downloadFiscalMonthPack(
	fiscalMes: string
): Promise<{ blob: Blob; filename?: string }> {
	return downloadBlob(`/fiscal-months/${encodeURIComponent(fiscalMes)}/pack`);
}

// ---------------------------------------------------------------------------
// Withdraws
// ---------------------------------------------------------------------------

export async function listWithdraws(fiscalMes: string): Promise<WithdrawListResponse> {
	return apiJson<WithdrawListResponse>(`/withdraws?fiscal_mes=${encodeURIComponent(fiscalMes)}`);
}

export async function createWithdraw(payload: CreateWithdrawPayload): Promise<WithdrawEntry> {
	return apiJson<WithdrawEntry>('/withdraws', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function updateWithdraw(
	id: number,
	payload: PatchWithdrawPayload
): Promise<WithdrawEntry> {
	return apiJson<WithdrawEntry>(`/withdraws/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function deleteWithdraw(id: number): Promise<void> {
	await apiJson(`/withdraws/${id}`, { method: 'DELETE' });
}

// ---------------------------------------------------------------------------
// Casa
// ---------------------------------------------------------------------------

export async function listCasaPeople(): Promise<{ items: CasaPerson[] }> {
	return apiJson<{ items: CasaPerson[] }>('/casa/people');
}

export async function createCasaPerson(name: string, id?: string): Promise<CasaPerson> {
	return apiJson<CasaPerson>('/casa/people', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ name, id })
	});
}

export async function deleteCasaPerson(personId: string): Promise<void> {
	await apiJson(`/casa/people/${encodeURIComponent(personId)}`, { method: 'DELETE' });
}

export async function listCasaFixedBills(): Promise<{ items: CasaFixedBill[] }> {
	return apiJson<{ items: CasaFixedBill[] }>('/casa/fixed-bills');
}

export async function updateCasaFixedBills(items: CasaFixedBill[]): Promise<{ items: CasaFixedBill[] }> {
	return apiJson<{ items: CasaFixedBill[] }>('/casa/fixed-bills', {
		method: 'PUT',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ items })
	});
}

export async function getCasaWorkspace(fiscalMes: string): Promise<CasaWorkspaceResponse> {
	return apiJson<CasaWorkspaceResponse>(
		`/casa/workspace?fiscal_mes=${encodeURIComponent(fiscalMes)}`
	);
}

export async function computeCasaSplit(payload: CasaComputeSplitPayload): Promise<CasaSplitPayload> {
	return apiJson<CasaSplitPayload>('/casa/compute-split', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function saveCasaMonth(
	fiscalMes: string,
	payload: CasaComputeSplitPayload
): Promise<CasaSummary> {
	return apiJson<CasaSummary>(`/casa/months/${encodeURIComponent(fiscalMes)}`, {
		method: 'PUT',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

// ---------------------------------------------------------------------------
// Fluxo
// ---------------------------------------------------------------------------

export async function getFluxo(fiscalMes: string): Promise<FluxoResponse> {
	return apiJson<FluxoResponse>(`/fluxo?fiscal_mes=${encodeURIComponent(fiscalMes)}`);
}

export async function getFluxoSeries(): Promise<FluxoSeriesResponse> {
	return apiJson<FluxoSeriesResponse>('/fluxo/series');
}

// ---------------------------------------------------------------------------
// Analytics
// ---------------------------------------------------------------------------

export async function getNfSeries(dateFrom: string, dateTo: string): Promise<NfSeriesResponse> {
	return apiJson<NfSeriesResponse>(
		`/analytics/nf-series?date_from=${dateFrom}&date_to=${dateTo}`
	);
}

// ---------------------------------------------------------------------------
// Cars / maintenance
// ---------------------------------------------------------------------------

export async function listCars(): Promise<{ items: Car[] }> {
	return apiJson<{ items: Car[] }>('/cars');
}

export async function createCar(payload: {
	name: string;
	id?: string;
	placa?: string;
	modelo?: string;
}): Promise<Car> {
	return apiJson<Car>('/cars', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function patchCar(
	carId: string,
	payload: { name?: string; placa?: string; modelo?: string }
): Promise<Car> {
	return apiJson<Car>(`/cars/${encodeURIComponent(carId)}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(payload)
	});
}

export async function deleteCar(carId: string): Promise<void> {
	await apiJson(`/cars/${encodeURIComponent(carId)}`, { method: 'DELETE' });
}

export async function listCarMaintenance(
	carId: string
): Promise<{ items: MaintenanceRecord[] }> {
	return apiJson<{ items: MaintenanceRecord[] }>(
		`/cars/${encodeURIComponent(carId)}/maintenance`
	);
}

export async function maintenanceParsePreview(
	carId: string,
	file: File
): Promise<MaintenancePreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<MaintenancePreview>(
		`/cars/${encodeURIComponent(carId)}/maintenance/parse-preview`,
		form
	);
}

export async function createMaintenance(
	carId: string,
	file: File,
	extracted: MaintenancePreview['extracted']
): Promise<MaintenanceRecord> {
	const form = new FormData();
	form.append('file', file);
	form.append('extracted', JSON.stringify(extracted));
	return apiForm<MaintenanceRecord>(`/cars/${encodeURIComponent(carId)}/maintenance`, form);
}

export async function getMaintenance(recordId: string): Promise<MaintenanceRecord> {
	return apiJson<MaintenanceRecord>(`/cars/maintenance/${encodeURIComponent(recordId)}`);
}

export async function deleteMaintenance(recordId: string): Promise<void> {
	await apiJson(`/cars/maintenance/${encodeURIComponent(recordId)}`, { method: 'DELETE' });
}

export async function addMaintenanceAttachment(
	recordId: string,
	file: File
): Promise<MaintenanceAttachment> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<MaintenanceAttachment>(
		`/cars/maintenance/${encodeURIComponent(recordId)}/attachments`,
		form
	);
}

export async function deleteMaintenanceAttachment(
	recordId: string,
	attId: string
): Promise<void> {
	await apiJson(
		`/cars/maintenance/${encodeURIComponent(recordId)}/attachments/${encodeURIComponent(attId)}`,
		{ method: 'DELETE' }
	);
}

/** Absolute-or-same-origin URL for embedding a download route in <img>/<video>. */
export function apiFileUrl(path: string): string {
	const p = path.startsWith('/') ? path : `/${path}`;
	return `${getApiBaseUrl()}${p}`;
}

// ---------------------------------------------------------------------------
// Financiamento
// ---------------------------------------------------------------------------

export async function financiamentoParsePreview(files: File[]): Promise<FinanciamentoPreview> {
	const form = new FormData();
	for (const f of files) form.append('files', f);
	return apiForm<FinanciamentoPreview>('/financiamento/parse-preview', form);
}

export async function createFinanciamentoAmortizacao(
	files: File[],
	payload: {
		payment_date: string;
		value: number;
		tipo_amortizacao: FinanciamentoTipo | null;
		doc_types: FinanciamentoDocType[];
	}
): Promise<FinanciamentoAmortizacao> {
	const form = new FormData();
	for (const f of files) form.append('files', f);
	form.append('payment_date', payload.payment_date);
	form.append('value', String(payload.value));
	if (payload.tipo_amortizacao) form.append('tipo_amortizacao', payload.tipo_amortizacao);
	form.append('doc_types', JSON.stringify(payload.doc_types));
	return apiForm<FinanciamentoAmortizacao>('/financiamento', form);
}

/** Attach more files to an existing amortização (value unchanged). */
export async function addFinanciamentoDocumentos(
	id: number,
	files: File[],
	docTypes: FinanciamentoDocType[]
): Promise<FinanciamentoAmortizacao> {
	const form = new FormData();
	for (const f of files) form.append('files', f);
	form.append('doc_types', JSON.stringify(docTypes));
	return apiForm<FinanciamentoAmortizacao>(`/financiamento/${id}/documents`, form);
}

export async function listFinanciamento(): Promise<FinanciamentoListResponse> {
	return apiJson<FinanciamentoListResponse>('/financiamento');
}

export async function deleteFinanciamentoAmortizacao(id: number): Promise<void> {
	await apiJson(`/financiamento/${id}`, { method: 'DELETE' });
}

/** API path for FilePreviewDialog / downloadBlob. */
export function financiamentoDocumentPath(amortizacaoId: number, docId: number): string {
	return `/financiamento/${amortizacaoId}/documents/${docId}`;
}

// ---------------------------------------------------------------------------
// Invoices
// ---------------------------------------------------------------------------

export async function invoiceParsePreview(file: File): Promise<InvoicePreview> {
	const form = new FormData();
	form.append('file', file);
	return apiForm<InvoicePreview>('/invoices/parse-preview', form);
}

export async function createInvoice(file: File, payload: CreateInvoicePayload): Promise<InvoiceEntry> {
	const form = new FormData();
	form.append('file', file);
	form.append('fiscal_mes', payload.fiscal_mes);
	form.append('quantity', String(payload.quantity));
	form.append('unit_price_usd', String(payload.unit_price_usd));
	form.append('subtotal_usd', String(payload.subtotal_usd));
	if (payload.company) form.append('company', payload.company);
	if (payload.invoice_number) form.append('invoice_number', payload.invoice_number);
	if (payload.invoice_date) form.append('invoice_date', payload.invoice_date);
	return apiForm<InvoiceEntry>('/invoices', form);
}

export async function listInvoices(fiscalMes?: string): Promise<InvoiceEntry[]> {
	const q = fiscalMes ? `?fiscal_mes=${encodeURIComponent(fiscalMes)}` : '';
	return apiJson<InvoiceEntry[]>(`/invoices${q}`);
}

export async function patchInvoiceFiscalMes(id: number, fiscalMes: string): Promise<InvoiceEntry> {
	return apiJson<InvoiceEntry>(`/invoices/${id}`, {
		method: 'PATCH',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ fiscal_mes: fiscalMes })
	});
}

export async function deleteInvoice(id: number): Promise<void> {
	await apiJson(`/invoices/${id}`, { method: 'DELETE' });
}

/** API path for FilePreviewDialog / downloadBlob. */
export function invoicePdfPath(id: number): string {
	return `/invoices/${id}/pdf`;
}
