<!--
  Blatt "Abspielen auf" am Handy: die Geräteliste (lib/components/remote/
  DeviceList.svelte) von unten eingeblendet. Steuern öffnet die Fernbedienung.
-->
<script>
  import DeviceList from '../../lib/components/remote/DeviceList.svelte';
  import { go } from '../router.js';
  import Blatt from './Blatt.svelte';

  let { onClose } = $props();
</script>

<Blatt label="Abspielen auf" {onClose}>
  <DeviceList onControl={(device) => go('/fern', { id: device.id })} onDone={onClose} />
</Blatt>
