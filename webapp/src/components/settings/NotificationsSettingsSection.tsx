import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { PlayIcon } from "lucide-react";
import {
  NOTIFICATION_SOUND_OPTIONS,
  getBrowserNotificationPermission,
  isNotificationSoundId,
  playNotificationSound,
  requestDesktopNotificationPermission,
  setDesktopNotificationsEnabled,
  setNotificationSoundId,
  setSoundNotificationsEnabled,
  useNotificationPreferences,
  type BrowserNotificationPermission,
} from "../../lib/notificationPreferences";
import { Button } from "../ui/button";
import { SettingsPanel, SettingsSection } from "./settings-layout";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup, FieldSeparator,
  FieldLabel,
} from "../ui/field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { Switch } from "../ui/switch";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

const PERMISSION_PROBLEMS: Partial<Record<BrowserNotificationPermission, string>> = {
  get unsupported() { return msg("settings.thisBrowserDoesNotSupportNotifications"); },
  get denied() { return msg("settings.notificationsAreBlockedInThisBrowser"); },
};

export function NotificationsSettingsSection() {
  const { t: msg } = useTranslation("ui");
  const preferences = useNotificationPreferences();
  const permission = getBrowserNotificationPermission();
  const permissionProblem = PERMISSION_PROBLEMS[permission];
  const desktopChecked = preferences.desktopEnabled && permission === "granted";
  const desktopUnavailable =
    permission === "unsupported" || (permission === "denied" && !preferences.desktopEnabled);

  async function handleDesktopCheckedChange(checked: boolean) {
    if (checked) {
      await requestDesktopNotificationPermission();
      return;
    }
    setDesktopNotificationsEnabled(false);
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title="Notifications"
        description={msg("settings.getAlertsForApprovalsInputRequestsAnd")}
      >
          <FieldGroup>
            <Field orientation="horizontal">
              <FieldContent>
                <FieldLabel htmlFor="desktop-notifications">
                  {msg("settings.desktopNotifications")}
                </FieldLabel>
                {permissionProblem && (
                  <FieldDescription>{permissionProblem}</FieldDescription>
                )}
              </FieldContent>
              <Switch
                id="desktop-notifications"
                checked={desktopChecked}
                disabled={desktopUnavailable}
                onCheckedChange={(checked) => {
                  void handleDesktopCheckedChange(checked);
                }}
              />
            </Field>
            <FieldSeparator />

            <Field orientation="horizontal">
              <FieldContent>
                <FieldLabel htmlFor="sound-notifications">
                  {msg("settings.soundNotifications")}
                </FieldLabel>
                {preferences.soundEnabled && (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <FieldLabel htmlFor="notification-sound">
                        {msg("settings.notificationSound")}
                      </FieldLabel>
                      <Select
                        value={preferences.soundId}
                        onValueChange={(nextSoundId) => {
                          if (isNotificationSoundId(nextSoundId)) {
                            setNotificationSoundId(nextSoundId);
                          }
                        }}
                      >
                        <SelectTrigger
                          id="notification-sound"
                          size="sm"
                          className="w-48"
                        >
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                        {NOTIFICATION_SOUND_OPTIONS.map((option) => (
                          <SelectItem key={option.id} value={option.id}>
                            {option.label}
                          </SelectItem>
                        ))}
                        </SelectContent>
                      </Select>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            type="button"
                            variant="outline"
                            size="icon-sm"
                            aria-label={msg("settings.previewNotificationSound")}
                            onClick={() => {
                              void playNotificationSound(preferences.soundId);
                            }}
                          >
                            <PlayIcon data-icon="inline-start" aria-hidden="true" />
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>{msg("settings.previewNotificationSound")}</TooltipContent>
                      </Tooltip>
                    </div>
                  </>
                )}
              </FieldContent>
              <Switch
                id="sound-notifications"
                checked={preferences.soundEnabled}
                onCheckedChange={(checked) => {
                  setSoundNotificationsEnabled(checked);
                }}
              />
            </Field>
          </FieldGroup>
      </SettingsPanel>
    </SettingsSection>
  );
}
