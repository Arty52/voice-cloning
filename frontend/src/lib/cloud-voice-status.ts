export function cloudVoiceIssueTitle(code?: string | null) {
  switch (code) {
    case "voice_verification_required": return "Verification Required"
    case "voice_capacity_blocked": return "Voice Slots Full"
    case "voice_operations_exhausted": return "Voice Operations Exhausted"
    case "voice_metadata_unavailable": return "Voice Limits Unavailable"
    case "voice_mutation_uncertain": return "Cloud Operation Needs Reconciliation"
    case "voice_registry_unavailable": return "Voice Rotation Unavailable"
    case "provider_permission": return "Provider Access Required"
    case "provider_rate_limit": return "Provider Rate Limit"
    default: return null
  }
}
