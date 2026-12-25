import {
  CheckCircle2Icon,
  EditIcon,
  GaugeIcon,
  MoreHorizontalIcon,
  PlugZapIcon,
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
import { SettingsAddButton, SettingsList, SettingsPanel, SettingsRow, SettingsRowDetails, SettingsSection } from "./settings-layout";

function providerKindLabel(providerKind: string, options: ConfigOptions): string {
  return options.provider_metadata[providerKind]?.label ?? providerKind;
}

function authStatusLabel(status: ProviderAuthStatus): string {
  if (status.auth_mode === "api_key") {
    return "API key";
  }
  switch (status.session_status) {
    case "connected":
      return "Connected";
    case "expired":
      return "Sign-in expired";
    default:
      return "Not connected";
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

  const details = [
    providerKindLabel(provider.kind, options),
    authStatus.email || authStatusLabel(authStatus),
  ];
  if (options.provider_metadata[provider.kind]?.supports_model_profiles === false) {
    details.push("Speech-to-text only");
  } else if (provider.supports_stt) {
    details.push("Speech-to-text");
  }

  return (
    <SettingsRow
      data-settings-provider-card=""
      title={provider.name}
      openLabel={`Edit ${provider.name}`}
      onOpen={onEdit}
      disabled={isBusy}
      actions={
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
      }
    >
      <SettingsRowDetails items={details.filter((detail) => detail !== provider.name)} />
    </SettingsRow>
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
          providers.length > 0 && (
            <SettingsAddButton empty={false} onClick={onCreate}>Add Provider</SettingsAddButton>
          )
        }
      >
        {providers.length === 0 ? (
          <EmptyState
            title="No providers configured"
            description="Connect an account or API key so the agent can use its models."
            action={<SettingsAddButton empty onClick={onCreate}>Add Provider</SettingsAddButton>}
          />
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
