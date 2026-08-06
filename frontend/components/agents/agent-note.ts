/**
 * `prior_mapping_note` is meant to be non-null only when an agent actually
 * recognised the file's shape from an earlier upload. The GRN agent does not
 * honour that: on a first upload it writes prose *saying* there was nothing to
 * reuse ("No prior GRN import found for this tenant; …") into the same field,
 * and it reports `prior_raw_upload_urns` it looked at but did not use — so
 * neither the note being present nor that list being non-empty means "recognised".
 *
 * Rather than greet a first-time uploader with a sparkle banner announcing that
 * nothing was recognised, treat an explicitly negative note as no note. The real
 * fix belongs in the GRN agent's prompt; this keeps the wizard honest meanwhile.
 */
const NEGATIVE_NOTE = /\bno prior\b|\bno earlier\b|\bnot (a |an )?(grn|inventory|prior)\b|\bnone found\b/i;

export function recognitionNote(note: string | null): string | null {
  if (!note || NEGATIVE_NOTE.test(note)) return null;
  return note;
}
