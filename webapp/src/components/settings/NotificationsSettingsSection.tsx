import { BellIcon, PlayIcon, Volume2Icon } from "lucide-react";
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
import { Checkbox } from "../ui/checkbox";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "../ui/field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

const PERMISSION_PROBLEMS: Partial<Record<BrowserNotificationPermission, string>> = {
  unsupported: "This browser does not support notifications.",
  denied: "Notifications are blocked in this browser.",
};

export function NotificationsSettingsSection() {
  const preferences = useNotificationPreferences();
  const permission = getBrowserNotificationPermission();
  const permissionProblem = PERMISSION_PROBLEMS[permission];
  const desktopChecked = preferences.desktopEnabled && permission === "granted";
  const desktopUnavailable =
    permission === "unsupported" || (permission === "denied" && !preferences.desktopEnabled);

  async function handleDesktopCheckedChange(checked: boolean | "indeterminate") {
    if (checked === true) {
      await requestDesktopNotificationPermission();
      return;
    }
    setDesktopNotificationsEnabled(false);
  }

  return (
    <SettingsSection>
      <SettingsPanel
        title="Notifications"
        description="Alerts you when the agent asks a question or a session finishes while this tab is in the background."
      >
          <FieldGroup>
            <Field orientation="horizontal">
              <Checkbox
                id="desktop-notifications"
                checked={desktopChecked}
                disabled={desktopUnavailable}
                onCheckedChange={(checked) => {
                  void handleDesktopCheckedChange(checked);
                }}
              />
              <FieldContent>
                <FieldLabel htmlFor="desktop-notifications">
                  <BellIcon data-icon="inline-start" />
                  Desktop notifications
                </FieldLabel>
                {permissionProblem && (
                  <FieldDescription>{permissionProblem}</FieldDescription>
                )}
              </FieldContent>
            </Field>

            <Field orientation="horizontal">
              <Checkbox
                id="sound-notifications"
                checked={preferences.soundEnabled}
                onCheckedChange={(checked) => {
                  setSoundNotificationsEnabled(checked === true);
                }}
              />
              <FieldContent>
                <FieldLabel htmlFor="sound-notifications">
                  <Volume2Icon data-icon="inline-start" />
                  Sound notifications
                </FieldLabel>
                {preferences.soundEnabled && (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <FieldLabel htmlFor="notification-sound">
                        Notification sound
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
                            aria-label="Preview notification sound"
                            onClick={() => {
                              void playNotificationSound(preferences.soundId);
                            }}
                          >
                            <PlayIcon data-icon="inline-start" aria-hidden="true" />
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>Preview notification sound</TooltipContent>
                      </Tooltip>
                    </div>
                  </>
                )}
              </FieldContent>
            </Field>
          </FieldGroup>
      </SettingsPanel>
    </SettingsSection>
  );
}
