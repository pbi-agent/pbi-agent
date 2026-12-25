import {
  CheckCircle2Icon,
  EditIcon,
  GaugeIcon,
  MoreHorizontalIcon,
  PlugZapIcon,
  PlusIcon,
  Trash2Icon,
  UnplugIcon,
} from "lucide-react";
import type { ConfigOptions, ProviderAuthStatus, ProviderView } from "../../types";
import { EmptyState } from "../shared/EmptyState";
import { Button } from "../ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { SettingsList, SettingsPanel, SettingsSection } from "./settings-layout";

function providerKindLabel(providerKind: string, options: ConfigOptions): string {
  return options.provider_metadata[providerKind]?.label ?? providerKind;
}

function authStatusLabel(status: ProviderAuthStatus): string {
  if (status.auth_mode === "api_key") {
    return "API key";
  }
  switch (status.session_status) {
    case "connected":
      return "connected";
    case "expired":
      return "expired";
    default:
      return "not connected";
  }
}

function supportsUsageLimits(provider: ProviderView): boolean {
  return (
    (provider.kind === "chatgpt" || provider.kind === "github_copilot") &&
    provider.auth_status.session_status === "connected"
  );
}

function ProviderCard({
  provider,
  options,
  isBusy,
  onEdit,
  onDelete,
  onConnect,
  onRefresh,
  onDisconnect,
  onShowUsage,
}: {
  provider: ProviderView;
  options: ConfigOptions;
  isBusy: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onConnect: () => void;
  onRefresh: () => void;
  onDisconnect: () => void;
  onShowUsage: () => void;
}) {
  const authStatus = provider.auth_status;
  const showAuthActions = provider.auth_mode !== "api_key";
  const showUsageAction = supportsUsageLimits(provider);


  const subtitleParts: string[] = [providerKindLabel(provider.kind, options)];
  if (authStatus.email) {
    subtitleParts.push(authStatus.email);
  } else {
    subtitleParts.push(authStatusLabel(authStatus));
  }

  if (options.provider_metadata[provider.kind]?.supports_model_profiles !== false) subtitleParts.push("Model profiles");
  if (provider.supports_stt) subtitleParts.push("STT");

  return (
    <div
      data-settings-provider-card=""
      className="relative flex min-w-0 items-start justify-between gap-3 rounded-lg border border-border p-3"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <button type="button" onClick={onEdit} disabled={isBusy} aria-label={`Edit ${provider.name}`}
          className="truncate text-left text-sm font-medium after:absolute after:inset-0 after:cursor-pointer focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring">
          {provider.name}
        </button>
        {subtitleParts.length > 0 && (
          <div className="text-xs wrap-anywhere text-muted-foreground">
            {subtitleParts.join(" · ")}
          </div>
        )}
      </div>
      <div className="relative flex shrink-0 items-center">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label={`Open actions for ${provider.name} provider`}
            >
              <MoreHorizontalIcon />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuGroup>
              {showAuthActions ? (
                <>
                  <DropdownMenuItem onClick={onConnect} disabled={isBusy}>
                    <PlugZapIcon />
                    {authStatus.has_session ? "Reconnect" : "Connect"}
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={onRefresh}
                    disabled={isBusy || !authStatus.can_refresh}
                  >
                    <CheckCircle2Icon />
                    Refresh
                  </DropdownMenuItem>
                  {showUsageAction ? (
                    <DropdownMenuItem onClick={onShowUsage}>
                      <GaugeIcon />
                      Usage
                    </DropdownMenuItem>
                  ) : null}
                  <DropdownMenuItem
                    onClick={onDisconnect}
                    disabled={isBusy || !authStatus.has_session}
                  >
                    <UnplugIcon />
                    Disconnect
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                </>
              ) : null}
              <DropdownMenuItem onClick={onEdit}>
                <EditIcon />
                Edit
              </DropdownMenuItem>
              <DropdownMenuItem
                variant="destructive"
                onClick={onDelete}
                disabled={isBusy}
              >
                <Trash2Icon />
                Delete
              </DropdownMenuItem>
            </DropdownMenuGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}

export function ProvidersSettingsSection({
  providers,
  options,
  busyProviderId,
  onCreate,
  onEdit,
  onDelete,
  onConnect,
  onRefresh,
  onDisconnect,
  onShowUsage,
}: {
  providers: ProviderView[];
  options: ConfigOptions;
  busyProviderId: string | null;
  onCreate: () => void;
  onEdit: (provider: ProviderView) => void;
  onDelete: (provider: ProviderView) => void;
  onConnect: (provider: ProviderView) => void;
  onRefresh: (providerId: string) => void;
  onDisconnect: (providerId: string) => void;
  onShowUsage: (provider: ProviderView) => void;
}) {
  return (
    <SettingsSection>
      <SettingsPanel
        title="Providers"
        actions={
          <Button type="button" variant="ghost" size="sm" onClick={onCreate}>
            <PlusIcon data-icon="inline-start" />
            Add Provider
          </Button>
        }
      >
        {providers.length === 0 ? (
          <EmptyState title="No providers configured" />
        ) : (
          <SettingsList>
            {providers.map((provider) => (
              <ProviderCard
                key={provider.id}
                provider={provider}
                options={options}
                isBusy={busyProviderId === provider.id}
                onEdit={() => onEdit(provider)}
                onDelete={() => onDelete(provider)}
                onConnect={() => onConnect(provider)}
                onRefresh={() => onRefresh(provider.id)}
                onDisconnect={() => onDisconnect(provider.id)}
                onShowUsage={() => onShowUsage(provider)}
              />
            ))}
          </SettingsList>
        )}
      </SettingsPanel>
    </SettingsSection>
  );
}
