import {
  BotIcon,
  BrainIcon,
  GlobeIcon,
  ImageIcon,
  MessageCircleQuestionMarkIcon,
  MonitorIcon,
  SearchIcon,
  TerminalIcon,
} from "lucide-react";

export const toolIcons = {
  computer: MonitorIcon,
  interact: MessageCircleQuestionMarkIcon,
  ask_form: MessageCircleQuestionMarkIcon,
  ask_user: MessageCircleQuestionMarkIcon,
  memory: BrainIcon,
  read_media: ImageIcon,
  read_web_url: GlobeIcon,
  shell: TerminalIcon,
  sub_agent: BotIcon,
  web_search: SearchIcon,
};

export function isKnownTool(name: string): name is keyof typeof toolIcons {
  return Object.hasOwn(toolIcons, name);
}
