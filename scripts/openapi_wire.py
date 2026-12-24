"""Bind demo operations to JSON wire types in the selected server revision."""

import json
from pathlib import Path
import re
import subprocess


# Method, path, request (- means no body, ? means optional), success variants.
# Keep this mapping explicit: a new route must not silently publish an empty schema.
BINDINGS = """
GET /v1/health - 200:HealthResponse
GET /v1/models - 200:ModelsListResponse
GET /v1/catalog - 200:CatalogResponse
GET /v1/balance - 200:BalanceResponse
GET /v1/server-info - 200:ConsumerServerInfoResponse
GET /v1/usage - 200:ConsumerUsageResponse
GET /v1/requests - 200:RequestsByClientResponse
GET /v1/requests/{id} - 200:PendingStatusResponse
POST /v1/grants GrantsRequest 200:GrantResponse
DELETE /v1/grants - 204
POST /v1/chat/completions ChatRequest 200:ChatResponse 202:AsyncAcceptedResponse
POST /v1/chat/completions/stream ChatRequest 200:sse
POST /v1/embeddings EmbeddingsRequest 200:EmbeddingsResponse
POST /v1/moderations ModerationsRequest 200:ModerationsResponse
POST /v1/decisions DecisionsRequest 200:DecisionsResponse
POST /v1/tokens/count TokenCountRequest 200:TokenCountResponse
POST /v1/images/generations ImagesRequest 200:ImagesResponse 202:AsyncAcceptedResponse
POST /v1/videos/generations VideosRequest 202:VideosAcceptedResponse
POST /v1/audio/speech AudioSpeechRequest 200:AudioSpeechResponse
POST /v1/audio/transcriptions AudioTranscriptionsRequest 200:AudioTranscriptionsResponse
POST /v1/audio/generations AudioGenerationRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/extend AudioGenerationExtendRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/cover AudioCoverRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/add-vocals AudioAddVocalsRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/add-instrumental AudioAddInstrumentalRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/remaster AudioRemasterRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/replace AudioGenerationReplaceRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/generations/stems AudioGenerationStemsRequest 200:AudioGenerationResponse 202:AsyncAcceptedResponse
POST /v1/audio/lyrics AudioLyricsRequest 200:AudioLyricsResponse
POST /v1/audio/lyrics/blend AudioLyricsBlendRequest 200:AudioLyricsResponse
POST /v1/audio/lyrics/aligned AudioLyricsAlignedRequest 200:AudioLyricsAlignedResponse
POST /v1/audio/styles AudioStylesRequest 200:AudioStylesResponse
GET /v1/audio/voices - 200:AudioVoicesListResponse
POST /v1/audio/voices AudioVoiceCreateRequest 201:AudioVoiceCreateResponse 202:AudioVoiceResponse,AudioVoiceEnrollmentResponse
GET /v1/audio/voices/{id} - 200:AudioVoiceResponse
DELETE /v1/audio/voices/{id} - 200:AudioVoiceDeleteResponse
POST /v1/audio/voices/{id}/reserve AudioVoiceReserveRequest 201:AudioVoiceCreateResponse 202:AudioVoiceEnrollmentResponse
POST /v1/audio/voices/enrollments/{id}/verification AudioVoiceVerificationRequest 201:AudioVoiceCreateResponse
POST /admin/_bootstrap/reset - 200:BootstrapResetResponse
GET /admin/admins - 200:AdminsListResponse
POST /admin/admins CreateAdminRequest 201:CreateAdminResponse
GET /admin/admins/me - 200:AdminMeResponse
GET /admin/admins/me/keys - 200:AdminKeysListResponse
POST /admin/admins/me/keys IssueAdminKeyRequest? 201:IssueAdminKeyResponse
GET /admin/admins/{id}/keys - 200:AdminKeysListResponse
POST /admin/admins/{id}/keys IssueAdminKeyRequest? 201:IssueAdminKeyResponse
DELETE /admin/admins/{id} - 204
DELETE /admin/admin-keys/{id} - 204
GET /admin/admission - 200:AdmissionStateResponse
GET /admin/audit-log - 200:AuditLogListResponse
GET /admin/bench - 200:BenchListResponse
POST /admin/bench BenchRequest 200:BenchDryRunResponse 202:BenchCreateResponse
DELETE /admin/bench - 200:BenchDeleteResponse
GET /admin/bench/{id} - 200:BenchRunItem
POST /admin/bench/{id}/cancel - 200:BenchCancelResponse
GET /admin/canary/last-run - 200:CanaryRunResponse
GET /admin/canary/probe-outcomes - 200:CanaryProbeOutcomesListResponse
POST /admin/canary/run - 200:CanaryDryRunResponse 202:CanaryRunAcceptedResponse
GET /admin/catalog-health - 200:CatalogHealthReportResponse
POST /admin/catalog-health/cleanup - 200:CatalogCleanupResponse
POST /admin/catalog/sync-all - 200:SyncCatalogAllResponse
GET /admin/consumer-access - 200:ConsumerAccessListResponse
PUT /admin/consumer-access SetConsumerAccessRequest 200:ConsumerAccessListResponse
GET /admin/consumer-access/dangling - 200:DanglingGrantsListResponse
GET /admin/consumer-accounts - 200:ConsumerAccountsListResponse
POST /admin/consumer-accounts CreateConsumerAccountRequest 201:ConsumerAccountResponse
PATCH /admin/consumer-accounts/bulk-reorder BulkReorderConsumerAccountsRequest 204
DELETE /admin/consumer-accounts/{id} - 204
GET /admin/consumer-model-priority - 200:ConsumerModelPriorityListResponse
POST /admin/consumer-model-priority UpsertConsumerModelPriorityRequest 200:ConsumerModelPriorityResponse
DELETE /admin/consumer-model-priority/{id} - 204
GET /admin/consumer-model-sell - 200:ConsumerModelSellListResponse
PATCH /admin/consumer-model-sell UpsertConsumerModelSellRequest 200:ConsumerModelSellVideoCardResponse 204
DELETE /admin/consumer-model-sell - 204
DELETE /admin/consumer-model-sell/video-card/cell - 200:ConsumerModelSellVideoCellResetResponse
POST /admin/consumer-model-sell/recompute ConsumerModelSellRecomputeRequest? 200:ConsumerModelSellRecomputeResponse 204
POST /admin/consumer-model-sell/reset-to-auto ConsumerModelSellResetRequest 200:ConsumerModelSellResetPlanResponse,ConsumerModelSellResetApplyResponse
POST /admin/consumer-spend/recompute - 200:AdminConsumerSpendRecomputeResponse
GET /admin/consumers - 200:ConsumersListResponse
POST /admin/consumers CreateConsumerRequest 201:ConsumerResponse
DELETE /admin/consumers - 200:BulkDeleteConsumersResponse
DELETE /admin/consumers/{id} - 204
PATCH /admin/consumers/{id} PatchConsumerRequest 204
DELETE /admin/consumers/{id}/webhook - 204
POST /admin/consumers/{id}/regenerate-key - 200:RegenerateKeyResponse
GET /admin/consumers/{id}/routing - 200:ConsumerRoutingResponse
GET /admin/db/connections - 200:AdminDBConnectionsResponse
GET /admin/error-logs - 200:ErrorLogsListResponse
POST /admin/error-logs/ack ErrorLogsAckRequest 200:ErrorLogsAckResponse
GET /admin/fx-rates - 200:AdminFXRatesResponse
GET /admin/fx-rates/history - 200:AdminFXRatesHistoryResponse
POST /admin/fx-rates/refresh - 200:AdminFXRatesRefreshResponse
GET /admin/languages - 200:AdminLanguagesListResponse
POST /admin/languages AdminCreateLanguageRequest 201:AdminLanguageResponse
PATCH /admin/languages/{code} AdminPatchLanguageRequest 200:AdminLanguageResponse
DELETE /admin/languages/{code} - 204
DELETE /admin/languages/{code}/ratios - 200:AdminLanguageResponse
GET /admin/messages - 200:AdminMessagesListResponse
POST /admin/messages/{id}/ack - 200:AdminMessageAckResponse
GET /admin/modality-classes - 200:ModalityClassesListResponse
GET /admin/model-aliases - 200:ModelAliasesListResponse
POST /admin/model-aliases CreateModelAliasRequest 201:ModelAliasResponse
DELETE /admin/model-aliases/{id} - 204
GET /admin/models - 200:AdminModelsListResponse
POST /admin/models CreateModelRequest 201:AdminModelResponse
POST /admin/models/merge AdminModelsMergeRequest 200:AdminModelsMergeResponse
POST /admin/models/deprecate AdminModelsDeprecateRequest 200:AdminModelsDeprecateResponse
PATCH /admin/models/{id} UpdateModelRequest 200:AdminModelResponse
DELETE /admin/models/{id} - 204
GET /admin/models/{id}/languages - 200:AdminModelLanguagesResponse
PUT /admin/models/{id}/languages AdminSetModelLanguagesRequest 200:AdminModelLanguagesResponse
GET /admin/ops/front-logs - 200:AdminFrontLogsResponse
GET /admin/price-history - 200:AdminPriceHistoryResponse
POST /admin/probe AdminProbeRequest 200:AdminProbeResponse
GET /admin/probes - 200:AdminProbesListResponse
DELETE /admin/probes - 200:AdminProbesDeleteResponse
GET /admin/provider-accounts - 200:ProviderAccountsListResponse
POST /admin/provider-accounts CreateProviderAccountRequest 201:ProviderAccountResponse
PATCH /admin/provider-accounts/{id} PatchProviderAccountRequest 204
DELETE /admin/provider-accounts/{id} - 204
DELETE /admin/provider-accounts/{id}/admin-api-key - 204
DELETE /admin/provider-accounts/{id}/billing-key - 204
DELETE /admin/provider-accounts/{id}/capacity-diagnostics - 204
DELETE /admin/provider-accounts/{id}/unit-rate - 204
POST /admin/provider-accounts/{id}/measure-capacity CapacityMeasureRequest? 200:BenchDryRunResponse 202:BenchCreateResponse
PUT /admin/provider-accounts/{id}/proxies SetAccountProxiesRequest 204
POST /admin/provider-accounts/{id}/refresh-balance - 200:AdminBalanceRefreshAccountResponse
POST /admin/provider-accounts/{id}/sync-catalog - 200:SyncCatalogResponse
GET /admin/provider-balances - 200:AdminProviderBalancesResponse
POST /admin/provider-balances/refresh - 200:AdminBalanceRefreshResponse
GET /admin/provider-models - 200:ProviderModelsListResponse
POST /admin/provider-models CreateProviderModelRequest 201:ProviderModelResponse
POST /admin/provider-models/enable-priced EnablePricedRequest 200:EnablePricedResponse
POST /admin/provider-models/measure-deferred-tools MeasureDeferredToolsRequest 200:MeasureDeferredToolsResponse
PATCH /admin/provider-models/{id} UpdateProviderModelRequest 200:ProviderModelResponse
DELETE /admin/provider-models/{id} - 204
POST /admin/provider-models/{id}/calibrate-cache - 200:CacheCalibrationResponse
PUT /admin/provider-models/{id}/delivery-features/{feature} DeliveryFeature 200:ProviderModelResponse
DELETE /admin/provider-models/{id}/delivery-features/{feature} - 200:ProviderModelResponse
PUT /admin/provider-models/{id}/free-rate/{axis} - 200:ProviderModelResponse
PUT /admin/provider-models/{id}/pricing-waiver - 200:ProviderModelResponse
DELETE /admin/provider-models/{id}/pricing-waiver - 200:ProviderModelResponse
GET /admin/provider-models/{id}/video-rate-card - 200:AdminVideoRateCardResponse
PUT /admin/provider-models/{id}/video-rate-card VideoRateCardWire 200:ProviderModelVideoCardResponse
GET /admin/provider-spend - 200:AdminProviderSpendResponse
GET /admin/provider-types - 200:ProviderTypesListResponse
PATCH /admin/provider-wallets/{id} PatchProviderWalletRequest 204
DELETE /admin/provider-wallets/{id} - 204
GET /admin/provider-wallets/{id}/balance-history - 200:WalletBalanceHistoryResponse
GET /admin/providers - 200:ProvidersListResponse
POST /admin/providers CreateProviderRequest 201:ProviderResponse
PATCH /admin/providers/{id} PatchProviderRequest 204
DELETE /admin/providers/{id} - 204
GET /admin/providers/{id}/deletion-impact - 200:DeletionImpactResponse
POST /admin/providers/{id}/snapshot-inheritance SnapshotInheritanceRequest 200:SnapshotInheritanceResponse
GET /admin/proxy-servers - 200:ProxyServersListResponse
POST /admin/proxy-servers CreateProxyServerRequest 201:ProxyServerResponse
PATCH /admin/proxy-servers/{id} PatchProxyServerRequest 204
DELETE /admin/proxy-servers/{id} - 204
POST /admin/proxy-servers/{id}/test ProxyTestRequest? 200:ProxyTestResponse
GET /admin/read-latency - 200:AdminReadLatencyResponse
GET /admin/ref-links - 200:RefLinkLogListResponse
GET /admin/request-bodies - 200:RequestBodyResponse
GET /admin/request-events - 200:RequestEventsListResponse
POST /admin/request-events/reverse-sale AdminReverseSaleRequest 200:AdminReverseSaleResponse
POST /admin/requests/rescue-videos AdminRescueVideosRequest 200:AdminRescueVideosPlanResponse,AdminRescueVideosApplyResponse
GET /admin/runtime - 200:AdminRuntimeResponse
POST /admin/runtime/restart AdminRestartRequest 202:AdminRestartAcceptedResponse
GET /admin/sell-price-modes - 200:SellPriceModesListResponse
PUT /admin/sell-price-modes/{modality_class_id} PutSellPriceModeRequest 200:SellPriceModeItemResponse
GET /admin/server-info - 200:ServerInfoResponse
GET /admin/settings/{key} - 200:SettingResponse
PATCH /admin/settings/{key} PatchSettingRequest 204
DELETE /admin/settings/{key} - 204
GET /admin/tables - 200:AdminTablesResponse
GET /admin/usage - 200:AdminUsageResponse
GET /admin/vendor-aliases - 200:VendorAliasesListResponse
POST /admin/vendor-aliases CreateVendorAliasRequest 201:VendorAliasResponse
DELETE /admin/vendor-aliases/{alias} - 204
GET /admin/vendors - 200:VendorsListResponse
POST /admin/vendors CreateVendorRequest 201:VendorResponse
PATCH /admin/vendors/{id} PatchVendorRequest 204
DELETE /admin/vendors/{id} - 204
"""


def bindings():
    rows = {}
    for line in BINDINGS.strip().splitlines():
        method, path, *contract = line.split()
        rows[method, path] = contract
    rates = ("audio-input audio-output cache-read cache-write-long cache-write image-input-per-image "
             "image-input image lyrics-alignment lyrics-blend lyrics-generation per-call stt "
             "style-expansion tts voice-creation").split()
    for field in [f"{rate}-rate" for rate in rates] + ["video-card", "input-output-rate", "long-prompt-multiplier"]:
        rows["DELETE", "/admin/consumer-model-sell/" + field] = ["-", "204"]
    fields = ("allowed-quantizations carries-documents carries-images carries-tools "
              "carries-image-output video-rate-card input-rate output-rate").split()
    for field in [f"{rate}-rate" for rate in rates] + fields:
        rows["DELETE", "/admin/provider-models/{id}/" + field] = ["-", "200:ProviderModelResponse"]
    for field in ("context-window", "embedding-dimensions", "max-output"):
        rows["DELETE", "/admin/models/{id}/" + field] = ["-", "200:AdminModelResponse"]
    return rows


def declarations(repo, tag):
    archive = subprocess.check_output([
        "git", "-C", str(repo), "archive", tag, "internal/transport/dto",
        "internal/infrastructure/upstream/types.go",
    ])
    types = json.loads(subprocess.check_output(
        ["go", "run", str(Path(__file__).with_name("wire-types.go"))], input=archive))
    types["DeliveryFeature"] = {"carries": "bool"}
    return types


REQUIRED = {
    "ErrorResponse": "errorCode errorMessage", "ChatMessage": "role",
    "AudioTranscriptionsRequest": "vendor model audio", "AudioInput": "b64_json media_type",
    "AudioLyricsRequest": "vendor model prompt", "AudioLyricsBlendRequest": "vendor model lyrics_a lyrics_b",
    "AudioLyricsAlignedRequest": "track_id", "AudioStylesRequest": "vendor model description",
    "AudioGenerationRequest": "vendor model prompt", "AudioVoiceReserveRequest": "sample",
    "AudioCoverRequest": "", "AudioAddVocalsRequest": "vendor model audio",
    "AudioAddInstrumentalRequest": "vendor model audio", "AudioRemasterRequest": "vendor model audio",
    "AudioGenerationReplaceRequest": "track_id start_s end_s", "AudioGenerationStemsRequest": "track_id",
    "AudioVoiceVerificationRequest": "recording", "DecisionsRequest": "vendor model input questions",
    "EmbeddingsRequest": "vendor model input", "ModerationsRequest": "vendor model input",
    "CreateAdminRequest": "login", "DeliveryFeature": "carries", "PatchSettingRequest": "value",
    "PutSellPriceModeRequest": "floor_bps", "AdminModelsMergeRequest": "pairs dry_run",
    "AdminModelsDeprecateRequest": "model_ids deprecated dry_run", "AdminRescueVideosRequest": "request_ids dry_run",
    "BulkReorderConsumerAccountsRequest": "consumer_id items", "BulkReorderConsumerAccountItem": "id priority",
    "AdminSetModelLanguagesRequest": "languages", "ConsumerModelSellResetRequest": "dry_run",
}

QUERY = {
    "GET /v1/models": "modality_class", "GET /v1/catalog": "modality_class",
    "DELETE /v1/grants": "model!", "GET /v1/usage": "from to group_by",
    "GET /admin/request-events": (
        "consumer_id model_id pending_id provider_id provider_account_id status mode after offset limit "
        "failover_depth_min since until cost_basis_source price_tiered upstream_response_id "
        "upstream_sub_provider own_voice_id client_request_id"),
    "GET /admin/request-bodies": "request_event_id!",
    "GET /admin/error-logs": (
        "consumer_id model_id pending_id origin acknowledged after client_request_id code exclude_codes "
        "limit min_status since until"),
    "GET /admin/usage": "from to bucket consumer_id include_test model_id",
    "GET /admin/provider-models": "provider_id dead auto_disabled enabled sync_disabled model_deprecated",
    "GET /admin/provider-spend": "provider_id! from to",
    "GET /admin/consumers/{id}/routing": "model model_id vendor",
    "GET /admin/models": "created_since deprecated supports_image_edit supports_audio_output",
    "GET /admin/messages": "after category limit severity unread",
    "GET /admin/audit-log": "action_type actor actor_admin_id limit offset since status target_id target_type until",
    "GET /admin/price-history": "cursor from limit model_id provider_id series to",
    "GET /admin/fx-rates/history": "currency cursor from limit to",
    "GET /admin/provider-wallets/{id}/balance-history": "since until",
    "GET /admin/read-latency": "limit", "GET /admin/runtime": "stacks",
    "GET /admin/ref-links": "limit request_id since task_id until",
    "GET /admin/ops/front-logs": "kind limit window",
    "GET /admin/bench": "limit model offset parent_id since status until vendor",
    "GET /admin/probes": "limit model offset since status until vendor",
    "DELETE /admin/probes": "older_than all", "DELETE /admin/bench": "older_than all",
    "DELETE /admin/consumers": "disposable is_test reason",
    "GET /admin/canary/probe-outcomes": "limit outcome probe_kind provider_account_id provider_model_id since",
    "POST /admin/canary/run": "dry_run force",
    "POST /admin/provider-models/{id}/calibrate-cache": "provider_account_id!",
}


def query_parameters(op):
    names = QUERY.get(op["summary"], "")
    if op["summary"].startswith(("DELETE /admin/consumer-model-sell", "PATCH /admin/consumer-model-sell")):
        names = "consumer_id! model_id!"
        if op["summary"].endswith("/cell"):
            names += " resolution! audio! input!"
    for token in names.split():
        key = token.rstrip("!")
        params = op.setdefault("parameters", [])
        param = next((p for p in params if p["in"] == "query" and p["name"] == key), None)
        if not param:
            typ = "integer" if key in {"limit", "offset", "failover_depth_min", "min_status"} else "string"
            param = {"name": key, "in": "query", "schema": {"type": typ}}
            params.append(param)
        if token.endswith("!"):
            param["required"] = True


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def array(items):
    return {"type": "array", "items": items}


def raw_field(owner, key):
    # RawMessage distinguishes absent, null and zero. Its shape comes from the decoder.
    if key in {"model_ids", "proxy_server_ids", "request_ids", "provider_model_ids"}:
        return array({"type": "string", "format": "uuid"})
    if key in {"languages", "pairs"}:
        return array(ref("AdminModelLanguageSetItem" if key == "languages" else "AdminModelsMergePair"))
    if key == "input" and owner in {"EmbeddingsRequest", "ModerationsRequest"}:
        return {"oneOf": [{"type": "string"}, array({"type": "string"})]}
    if key == "video_card":
        return ref("VideoRateCardWire")
    if owner == "UpsertConsumerModelSellRequest":
        if key == "long_prompt_multiplier":
            return {"type": "number", "minimum": 1, "maximum": 100, "multipleOf": 0.01}
        if key == "sell_video_anchor":
            return {"type": "string", "enum": ["first", "max"]}
    if key == "error" and owner == "PendingStatusResponse":
        return ref("AsyncError")
    if key in ("cache_diagnostics", "input_schema", "parameters", "response_format", "cache_control"):
        return {"type": "object"}
    if key in ("defer_loading", "response_format_required", "policy_required"):
        return {"type": "boolean"}
    if key == "tool_choice":
        return {"oneOf": [{"type": "string"}, {"type": "object"}]}
    if key == "allowed_quantizations":
        return array({"type": "string"})
    if owner == "UpdateProviderModelRequest" and (
        "_per_1m" in key or key in {"per_call", "image_input_per_image", "voice_creation",
                                    "lyrics_generation", "lyrics_alignment", "lyrics_blend", "style_expansion"}
    ):
        return {"type": "integer"}
    if not owner.endswith("Request"):
        return {}
    if key in ("dry_run enabled is_test disposable excluded use_proxy is_default capture_bodies "
               "images_async expose_cost_basis deprecated all route_last").split() or key.startswith(("carries_", "supports_")):
        return {"type": "boolean"}
    if key in ("priority floor_bps max_output_tokens embedding_dimensions context_window_tokens "
               "min_charge_usd_micro modality_class_id").split() or key.endswith("_base_micro"):
        return {"type": "integer"}
    if key in {"bytes_per_char", "chars_per_sec", "chars_per_token", "unit_rate_rub_per_million"}:
        return {"type": "number"}
    if key in ("login label name model reason plan_sha256 consumer_id model_id api_key wallet_id "
               "vendor_id provider_id display_name upstream_id admin_api_key billing_key billing_account_id "
               "base_currency webhook_url webhook_secret base_url url user cache_ttl reasoning_context "
               "reasoning_mode vocal_gender protocol subpath pricing_currency price_source max_tokens_field "
               "thinking_mode image_mode_fallback deprecated_reason sell_tts_unit").split():
        return {"type": "string"}
    return {}


class Schemas:
    def __init__(self, types):
        self.types = types
        self.schemas = {}

    def schema(self, typ, owner="", key=""):
        typ = typ.lstrip("*")
        if typ.startswith("[]"):
            return array(self.schema(typ[2:], owner))
        if typ.startswith("map[string]"):
            return {"type": "object", "additionalProperties": self.schema(typ[11:], owner)}
        if typ in {"any", "json.RawMessage"}:
            return raw_field(owner, key)
        if typ == "time.Time":
            return {"type": "string", "format": "date-time"}
        if typ == "json.Number":
            return {"type": "number"}
        if re.fullmatch("u?int[0-9]*", typ):
            return {"type": "integer"}
        if typ in {"string", "bool", "float64"}:
            return {"type": {"bool": "boolean", "float64": "number"}.get(typ, typ)}
        if typ == "ChatStop":
            return {"oneOf": [{"type": "string"}, array({"type": "string"})]}
        if typ == "VideoDurationsWire":
            return {"oneOf": [array({"type": "integer"}), self.schema("videoDurationRangeWire")]}
        if owner.startswith("upstream.") and not typ.startswith("upstream."):
            typ = "upstream." + typ
        if typ not in self.types:
            raise ValueError(f"Unmapped JSON type: {owner}.{key}: {typ}")
        if isinstance(self.types[typ], str):
            return self.schema(self.types[typ], owner, key)
        name = typ.removeprefix("upstream.")
        if name not in self.schemas:
            properties = {}
            self.schemas[name] = {"type": "object", "properties": properties}
            for field, value in self.types[typ].items():
                if field.startswith("+"):
                    self.schema(value)
                    properties.update(self.schemas[value]["properties"])
                else:
                    properties[field] = self.schema(value, typ, field)
            if name in REQUIRED:
                self.require(name, REQUIRED[name].split())
        return ref(name)

    def require(self, name, fields):
        missing = set(fields) - self.schemas[name]["properties"].keys()
        if missing:
            raise ValueError(f"{name}: required fields missing from wire type: {sorted(missing)}")
        if fields:
            self.schemas[name]["required"] = fields


def music_types(types):
    # The Go decoder accepts different subsets of the same DTO for each operation.
    source = types.get("AudioGenerationReworkRequest")
    if not source:
        return
    common = "vendor model audio max_mode"
    style = " style negative_style title"
    vocals = style + " lyrics prompt vocal_gender"
    variants = {
        "AudioCoverRequest": vocals + " instrumental track_id strength seed",
        "AudioAddVocalsRequest": vocals,
        "AudioAddInstrumentalRequest": style,
        "AudioRemasterRequest": " variation",
    }
    for name, fields in variants.items():
        keys = (common + fields).split()
        if "response_format" in source:
            keys.append("response_format")
        else:  # 2.29 predates cover by track ID.
            keys = [k for k in keys if k not in {"track_id", "strength", "seed"}]
        types[name] = {k: source[k] for k in keys}
    if set(source) != set().union(*(types[name] for name in variants)):
        raise ValueError("Review new audio rework fields against the operation decoders")


def music_constraints(schemas):
    if "AudioCoverRequest" not in schemas:
        return
    for name in ("AudioCoverRequest", "AudioAddVocalsRequest", "AudioAddInstrumentalRequest",
                 "AudioRemasterRequest", "AudioGenerationReplaceRequest", "AudioGenerationStemsRequest",
                 "AudioGenerationRequest", "AudioGenerationExtendRequest"):
        if name not in schemas:
            continue
        schema = schemas[name]
        fields = schema["properties"]
        if name != "AudioGenerationRequest":
            schema["additionalProperties"] = False
        if "track_id" in fields:
            fields["track_id"]["format"] = "uuid"
        if "response_format" in fields:
            fields["response_format"].update(enum=["mp3", "wav"], default="mp3")
        if "seed" in fields:
            fields["seed"]["minimum"] = 0
        if "vocal_gender" in fields:
            fields["vocal_gender"]["enum"] = ["male", "female"]
        if "audio" in fields:
            fields["audio"].update(pattern=r"^(https://|data:audio/(mpeg|wav|mp4);base64,)",
                                   description="HTTPS URL or base64 data URI (up to 25 MiB decoded).")
            for key in ("vendor", "model", "lyrics", "prompt"):
                if key in fields:
                    fields[key]["pattern"] = r"\S"
    cover = schemas["AudioCoverRequest"]
    modes = [{"required": ["lyrics"]}, {"required": ["prompt"]}]
    schemas["AudioAddVocalsRequest"]["oneOf"] = modes
    cover["oneOf"] = modes + [{"required": ["instrumental"], "properties": {"instrumental": {"enum": [True]}}}]
    cover["description"] = "Choose exactly one of lyrics, prompt or instrumental: true."
    upload = ["vendor", "model", "audio"]
    if "track_id" in cover["properties"]:
        cover["properties"]["strength"].update(minimum=0, maximum=1, default=0.5)
        cover["anyOf"] = [
            {"required": upload, "not": {"required": ["track_id"]}},
            {"required": ["track_id"], "not": {"anyOf": [{"required": [k]} for k in upload]}},
        ]
    else:
        cover["required"] = upload
    schemas["AudioRemasterRequest"]["properties"]["variation"].update(
        enum=["subtle", "normal", "high"], default="normal")
    if "AudioGenerationReplaceRequest" in schemas:
        fields = schemas["AudioGenerationReplaceRequest"]["properties"]
        fields["start_s"]["minimum"] = 0
        fields["end_s"].update(minimum=0, exclusiveMinimum=True,
                               description="Seconds. Must exceed start_s and not exceed the known track length.")
        schemas["AudioGenerationOut"]["properties"]["stem"].update(
            description="Part name from the provider, typically bass, drums, vocals or other.", example="vocals")
        song = schemas["AudioGenerationRequest"]["properties"]
        song["n"]["enum"] = [1]
        song["bpm"]["minimum"] = song["duration_seconds"]["minimum"] = 1
        song["duration_seconds"]["description"] = "Route limits are reported in parameters_ignored."
        image = schemas["AudioGenerationImage"]
        image.update(additionalProperties=False, oneOf=[{"required": ["url"]}, {"required": ["data_url"]}])
        image["properties"]["url"]["pattern"] = "^https://"
        image["properties"]["data_url"]["pattern"] = "^data:image/(png|jpeg|webp|gif);base64,"
        extend = schemas["AudioGenerationExtendRequest"]
        extend["required"] = ["track_id", "continue_at"]
        extend["properties"]["continue_at"].update(minimum=0, exclusiveMinimum=True)
        extend["properties"]["extend_seconds"].update(minimum=1, maximum=164, default=60)
        track = {"track_id": "7b10425a-8602-4420-a35c-d3cb221fa36b"}
        schemas["AudioGenerationReplaceRequest"]["example"] = {**track, "start_s": 0, "end_s": 12.5}
        schemas["AudioGenerationStemsRequest"]["example"] = track
    audio = {"vendor": "suno", "model": "suno-v6", "audio": "https://example.org/clip.mp3"}
    cover["example"] = {**audio, "instrumental": True}
    schemas["AudioAddVocalsRequest"]["example"] = {**audio, "prompt": "A song about summer"}
    schemas["AudioAddInstrumentalRequest"]["example"] = {**audio, "style": "acoustic"}
    schemas["AudioRemasterRequest"]["example"] = {**audio, "variation": "subtle"}


def attach(spec, types):
    music_types(types)
    wire = Schemas(types)
    wire.schema("ErrorResponse")
    mapping = bindings()
    special = {("GET", "/robots.txt"), ("HEAD", "/robots.txt"),
               ("GET", "/v1/refs/{token}"), ("HEAD", "/v1/refs/{token}")}
    routes = {(m.upper(), p) for p, ms in spec["paths"].items() for m in ms}
    unknown = routes - mapping.keys() - special
    if unknown:
        raise ValueError("Review new routes and add wire bindings: " + str(sorted(unknown)))
    for method, path in sorted(routes):
        op = spec["paths"][path][method.lower()]
        required = op.pop("required_fields", [])
        if (method, path) in special:
            op["responses"] = dict(sorted(op["responses"].items()))
            for code, result in op["responses"].items():
                if method == "HEAD":
                    result.pop("content", None)
                elif not code.startswith("2"):
                    result["content"] = {"application/json": {"schema": ref("ErrorResponse")}}
            continue
        query_parameters(op)
        body, *responses = mapping[method, path]
        if body != "-":
            name = body.rstrip("?")
            schema = wire.schema(name)
            if name not in REQUIRED:
                wire.require(name, required)
            op["requestBody"] = {"required": not body.endswith("?"),
                                 "content": {"application/json": {"schema": schema}}}
        before = op["responses"]
        errors = {k: v for k, v in before.items() if not k.startswith("2")}
        for error in errors.values():
            error.setdefault("content", {}).setdefault("application/json", {})["schema"] = ref("ErrorResponse")
        op["responses"] = {}
        for response in responses:
            code, _, names = response.partition(":")
            result = {"description": {"201": "Created", "202": "Accepted", "204": "No content"}.get(code, "Success")}
            if names:
                if names == "sse":
                    result = before[code]
                else:
                    variants = [wire.schema(t) for t in names.split(",")]
                    schema = variants[0] if len(variants) == 1 else {"anyOf": variants}
                    result["content"] = {"application/json": {"schema": schema}}
                    previous = before.get(code, {})
                    if "headers" in previous:
                        result["headers"] = previous["headers"]
                    if "text/event-stream" in previous.get("content", {}):
                        result["content"]["text/event-stream"] = {"schema": {"type": "string"}}
            op["responses"][code] = result
        op["responses"].update(errors)

    for name in ("AdminModelLanguageSetItem", "AdminModelsMergePair", "AsyncError", "VideoRateCardWire"):
        wire.schema(name)
    message = wire.schemas["ChatMessage"]["properties"]
    message["content"] = {"oneOf": [{"type": "string", "nullable": True}, array(wire.schema("upstream.ContentPart"))]}
    chat = wire.schemas["ChatRequest"]["properties"]
    chat["messages"]["minItems"] = 1
    if "vendor" not in wire.schemas["ChatRequest"]["required"]:
        chat["vendor"]["description"] = "Optional for a unique model name, alias or vendor/name reference."
        chat["stream"]["description"] = "Return server-sent events instead of one JSON response."
        chat["stream"]["nullable"] = True
    wire.schemas["ChatRequest"]["example"] = {
        "vendor": "local", "model": "fixture-chat", "messages": [{"role": "user", "content": "Hello"}]}
    wire.schemas["AudioInput"]["properties"]["media_type"]["enum"] = ["audio/wav", "audio/mpeg"]
    wire.schemas["DecisionsRequest"]["properties"]["input"] = {"type": "string"}
    wire.schemas["EmbeddingsRequest"]["properties"]["encoding_format"]["enum"] = ["float"]
    wire.schemas["EmbeddingsRequest"]["properties"]["dimensions"]["minimum"] = 1
    music_constraints(wire.schemas)
    spec["components"]["schemas"] = dict(sorted(wire.schemas.items()))
