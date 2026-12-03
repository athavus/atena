import { Tabs } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { Colors } from "../../../constants/Colors";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Platform } from "react-native";
import type { ComponentProps } from "react";

type IoniconName = ComponentProps<typeof Ionicons>["name"];

function renderTabIcon(name: IoniconName) {
  function TabBarIcon({ color, size }: { color: string; size: number }) {
    return <Ionicons name={name} size={size} color={color} />;
  }
  TabBarIcon.displayName = `TabBarIcon(${name})`;
  return TabBarIcon;
}

export default function TabLayout() {
  const insets = useSafeAreaInsets();
  const androidExtraPadding = insets.bottom > 0 ? insets.bottom - 5 : 0;
  const tabBarHeight = Platform.OS === "ios" ? 88 : 65 + androidExtraPadding;

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: Colors.text,
        tabBarInactiveTintColor: Colors.textSecondary,
        tabBarStyle: {
          backgroundColor: Colors.background,
          borderTopColor: Colors.border,
          borderTopWidth: 1,
          height: tabBarHeight,
          paddingBottom: insets.bottom > 0 ? insets.bottom : 10,
          paddingTop: 8,
        },
        tabBarLabelStyle: {
          fontSize: 12,
          fontWeight: "500",
        },
      }}
    >
      <Tabs.Screen
        name="home"
        options={{
          title: "Início",
          tabBarIcon: renderTabIcon("home-outline"),
        }}
      />
      <Tabs.Screen
        name="add"
        options={{
          title: "Corrigir",
          tabBarIcon: renderTabIcon("add-circle-outline"),
        }}
      />
      <Tabs.Screen
        name="history"
        options={{
          title: "Histórico",
          tabBarIcon: renderTabIcon("time-outline"),
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: "Perfil",
          tabBarIcon: renderTabIcon("person-outline"),
        }}
      />
    </Tabs>
  );
}
