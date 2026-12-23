<!--
  TubeVault - Filter der ausgeschlossenen Videos (Aufräumen): Grund und Kanal,
  je mit Zähler. Eine Wahl bleibt sichtbar, auch wenn der andere Filter nichts
  davon übrig lässt.
-->
<script>
  import ChoiceMenu from '../common/ChoiceMenu.svelte';
  import { exclusionLabel } from '../../utils/exclusionKinds.js';

  let { kind = null, channelId = null, offer, onchange } = $props();

  let kinds = $derived([{ id: null, label: 'Alle Gründe' },
    ...(!kind || offer.kinds.some((k) => k.kind === kind) ? offer.kinds : [...offer.kinds, { kind, videos: 0 }])
      .map((k) => ({ id: k.kind, label: exclusionLabel(k.kind), count: k.videos }))]);
  let channels = $derived([{ id: null, label: 'Alle Kanäle' },
    ...(!channelId || offer.channels.some((c) => c.channel_id === channelId) ? offer.channels
      : [...offer.channels, { channel_id: channelId, channel_name: 'Gewählter Kanal', videos: 0 }])
      .map((c) => ({ id: c.channel_id, label: c.channel_name || c.channel_id, count: c.videos }))]);
</script>

<div class="tv-leiste">
  <ChoiceMenu label="Grund" options={kinds} selected={kind} neutral={null} onpick={(o) => onchange({ kind: o.id, channelId })} />
  <ChoiceMenu label="Kanal" options={channels} selected={channelId} neutral={null} onpick={(o) => onchange({ kind, channelId: o.id })} />
</div>
