<script lang="ts">
	import { toast } from 'svelte-sonner';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import * as Card from '$lib/components/ui/card/index.js';
	import { Button, buttonVariants } from '$lib/components/ui/button/index.js';
	import { ArrowLeft, Copy } from 'lucide-svelte';

	type Step = { file: string; title: string; caption: string };

	const steps: Step[] = [
		{
			file: '01-emitente-tomador.png',
			title: 'Emitente, Tomador e Destinatário',
			caption: 'Tomador no Exterior, com NIF informado e endereço da empresa contratante.'
		},
		{
			file: '02-local-prestacao.png',
			title: 'Local da prestação do serviço',
			caption: 'País: Estados Unidos.'
		},
		{
			file: '03-servico-prestado.png',
			title: 'Serviço prestado',
			caption: 'Código 01.01.01, exportação de serviço, descrição, NBS e indicador da operação.'
		},
		{
			file: '04-comercio-exterior.png',
			title: 'Informações de comércio exterior',
			caption: 'Consumo no exterior, moeda USD e valor em dólar.'
		},
		{
			file: '05-valores-tributacao.png',
			title: 'Valores e tributação',
			caption: 'Valor em reais, ISSQN de exportação e PIS/COFINS sem incidência.'
		},
		{
			file: '06-ibs-cbs.png',
			title: 'IBS/CBS e valor aproximado dos tributos',
			caption: 'Classificação 410004 (exportações) e valores zerados.'
		}
	];

	const description =
		'Prestação de serviços de análise e desenvolvimento de sistemas, incluindo programação e implementação de softwares, realizados para a empresa Luma Health Inc., localizada em 3 East 3rd Ave Suite 401, San Mateo, CA 94401, EUA. Pagamento via Higlobe. Valor em Dólar 4779,17. Cotação 5,5951 BRL. Spread de 0,2%.';

	async function copyText(text: string): Promise<boolean> {
		// navigator.clipboard only exists in secure contexts; the LAN app runs on plain http.
		if (navigator.clipboard?.writeText) {
			try {
				await navigator.clipboard.writeText(text);
				return true;
			} catch {
				// fall through to the legacy path
			}
		}
		const area = document.createElement('textarea');
		area.value = text;
		area.style.position = 'fixed';
		area.style.opacity = '0';
		document.body.appendChild(area);
		area.select();
		try {
			return document.execCommand('copy');
		} finally {
			area.remove();
		}
	}

	async function handleCopy() {
		if (await copyText(description)) toast.success('Texto copiado');
		else toast.error('Falha ao copiar');
	}
</script>

<div class="space-y-6">
	<PageHeader
		title="Guia de preenchimento da NFS-e"
		description="Como preencher a nota fiscal de serviço para o cliente nos EUA no portal da prefeitura."
	>
		{#snippet actions()}
			<a href="/nfs" class={buttonVariants({ variant: 'outline' })}>
				<ArrowLeft class="h-4 w-4" />
				Voltar para Notas Fiscais
			</a>
		{/snippet}
	</PageHeader>

	{#each steps as step, i}
		<Card.Root>
			<Card.Header>
				<Card.Title class="text-base">{i + 1}. {step.title}</Card.Title>
				<Card.Description>{step.caption}</Card.Description>
			</Card.Header>
			<Card.Content>
				<img
					src="/guia-nf/{step.file}"
					alt="Portal da NFS-e: {step.title}"
					loading="lazy"
					class="w-full rounded-md border border-border"
				/>
			</Card.Content>
		</Card.Root>

		{#if i === 2}
			<Card.Root>
				<Card.Header>
					<Card.Title class="text-base">Texto da descrição do serviço</Card.Title>
					<Card.Description>
						Cole no campo "Descrição Serviço". Troque o valor em dólar, a cotação e o spread em
						cada nota.
					</Card.Description>
				</Card.Header>
				<Card.Content class="space-y-3">
					<p class="rounded-md border border-border bg-muted/30 p-3 text-sm">{description}</p>
					<Button variant="outline" onclick={handleCopy}>
						<Copy class="h-4 w-4" />
						Copiar
					</Button>
				</Card.Content>
			</Card.Root>
		{/if}
	{/each}
</div>
