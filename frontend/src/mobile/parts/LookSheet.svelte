<!-- Blatt mit der Wahl des Layouts; sie gilt sofort und bleibt auf diesem Gerät gemerkt. -->
<script>
  import LookPicker from '../../lib/components/settings/LookPicker.svelte';
  import Blatt from './Blatt.svelte';

  let { onClose } = $props();
</script>

<Blatt label="Layout" {onClose}><LookPicker /></Blatt>
