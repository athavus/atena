import { Ionicons } from "@expo/vector-icons";
// [OCR DESATIVADO] import * as ImagePicker from "expo-image-picker";
import { useRouter } from "expo-router";
import { useState, useEffect } from "react";
import {
  Alert,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  ActivityIndicator,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import Header from "../../../components/Header";
import { Colors } from "../../../constants/Colors";
import { Fonts } from "../../../constants/Fonts";
import { api } from "../../../utils/api";
import AsyncStorage from "@react-native-async-storage/async-storage";

const MIN_TITULO_LENGTH = 20;
const MAX_TITULO_LENGTH = 200;
const MIN_TEXTO_LENGTH = 300;
const MAX_TEXTO_LENGTH = 5000;

function validateEssayInput(titulo: string, texto: string): string | null {
  if (
    titulo.length < MIN_TITULO_LENGTH ||
    titulo.length > MAX_TITULO_LENGTH
  ) {
    return `O título deve ter entre ${MIN_TITULO_LENGTH} e ${MAX_TITULO_LENGTH} caracteres.`;
  }
  if (texto.length < MIN_TEXTO_LENGTH || texto.length > MAX_TEXTO_LENGTH) {
    return `A redação deve ter entre ${MIN_TEXTO_LENGTH} e ${MAX_TEXTO_LENGTH} caracteres.`;
  }
  return null;
}

function isEssayValid(titulo: string, texto: string): boolean {
  return (
    titulo.length >= MIN_TITULO_LENGTH &&
    titulo.length <= MAX_TITULO_LENGTH &&
    texto.length >= MIN_TEXTO_LENGTH &&
    texto.length <= MAX_TEXTO_LENGTH
  );
}

function isInvalidLength(length: number, minLength: number): boolean {
  return length > 0 && length < minLength;
}

function getHelperMessage(textoLength: number, tituloLength: number): string {
  if (textoLength < MIN_TEXTO_LENGTH) {
    return "Sua redação precisa ter pelo menos 300 caracteres para ser enviada.";
  }
  if (tituloLength < MIN_TITULO_LENGTH) {
    return "O título é muito curto.";
  }
  return "";
}

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/* [OCR DESATIVADO - feature não entrará nesta release]
async function pickEssayImageUri(
  source: "camera" | "gallery",
): Promise<string | null> {
  const isCamera = source === "camera";
  const permission = isCamera
    ? await ImagePicker.requestCameraPermissionsAsync()
    : await ImagePicker.requestMediaLibraryPermissionsAsync();

  if (permission.status !== "granted") {
    Alert.alert(
      "Permissão necessária",
      isCamera
        ? "Precisamos de acesso à sua câmera para tirar uma foto da redação."
        : "Precisamos de acesso à sua galeria para escolher uma foto da redação.",
    );
    return null;
  }

  const options: ImagePicker.ImagePickerOptions = {
    mediaTypes: ["images"],
    quality: 0.8,
  };
  const result = isCamera
    ? await ImagePicker.launchCameraAsync(options)
    : await ImagePicker.launchImageLibraryAsync(options);

  if (result.canceled || !result.assets?.[0]?.uri) {
    return null;
  }
  return result.assets[0].uri;
}

function applyExtractedText(
  extractedText: string,
  currentText: string,
  onUpdateText: (value: string) => void,
) {
  const cleaned = extractedText.trim();
  if (!cleaned) {
    Alert.alert("Aviso", "Nenhum texto legível foi encontrado na imagem.");
    return;
  }

  if (!currentText.trim()) {
    onUpdateText(cleaned);
    return;
  }

  Alert.alert(
    "Substituir texto?",
    "Já existe texto no campo da redação. Deseja substituir pelo texto escaneado ou anexar ao final?",
    [
      { text: "Cancelar", style: "cancel" },
      {
        text: "Anexar",
        onPress: () => onUpdateText(`${currentText.trimEnd()}\n\n${cleaned}`),
      },
      {
        text: "Substituir",
        style: "destructive",
        onPress: () => onUpdateText(cleaned),
      },
    ],
  );
}

function promptScanEssaySource(
  onSelectSource: (source: "camera" | "gallery") => void,
) {
  Alert.alert(
    "Escanear Redação",
    "Escolha como deseja enviar a foto da sua redação manuscrita:",
    [
      { text: "Tirar Foto", onPress: () => onSelectSource("camera") },
      { text: "Escolher da Galeria", onPress: () => onSelectSource("gallery") },
      { text: "Cancelar", style: "cancel" },
    ],
  );
}

function renderScanButtonContent(isExtracting: boolean) {
  if (isExtracting) {
    return (
      <>
        <ActivityIndicator size="small" color={Colors.primary} />
        <Text style={styles.scanButtonText}>Lendo...</Text>
      </>
    );
  }
  return (
    <>
      <Ionicons name="camera-outline" size={14} color={Colors.primary} />
      <Text style={styles.scanButtonText}>Escanear foto</Text>
    </>
  );
}
*/

async function saveEssayDraft(titulo: string, texto: string): Promise<void> {
  if (!titulo && !texto) return;
  try {
    await AsyncStorage.setItem(
      "atena_draft",
      JSON.stringify({ titulo, texto }),
    );
  } catch {}
}

async function promptRestoreDraft(
  onRestore: (titulo: string, texto: string) => void,
): Promise<void> {
  try {
    const draft = await AsyncStorage.getItem("atena_draft");
    if (!draft) return;

    const { titulo: dTitulo, texto: dTexto } = JSON.parse(draft);
    if (!dTitulo && !dTexto) return;

    Alert.alert(
      "Restaurar Rascunho",
      "Você tem um rascunho salvo. Deseja restaurá-lo?",
      [
        {
          text: "Descartar",
          style: "destructive",
          onPress: () => AsyncStorage.removeItem("atena_draft"),
        },
        {
          text: "Restaurar",
          onPress: () => onRestore(dTitulo, dTexto),
        },
      ],
    );
  } catch {}
}

function renderTextoFooter(textoLength: number, isTextoInvalido: boolean) {
  if (isTextoInvalido) {
    return (
      <Text style={styles.errorText}>
        Mínimo de {MIN_TEXTO_LENGTH} caracteres necessários
      </Text>
    );
  }
  return <Text style={styles.charCount}>{textoLength} caracteres</Text>;
}

function renderSubmitContent(isLoading: boolean, podeEnviar: boolean) {
  if (isLoading) {
    return (
      <>
        <ActivityIndicator size="small" color={Colors.background} />
        <Text style={styles.submitButtonText}>Enviando...</Text>
      </>
    );
  }
  return (
    <>
      <Ionicons
        name="send"
        size={20}
        color={podeEnviar ? Colors.background : Colors.textSecondary}
      />
      <Text
        style={[
          styles.submitButtonText,
          !podeEnviar && styles.submitButtonTextDisabled,
        ]}
      >
        Enviar para Correção
      </Text>
    </>
  );
}

export default function AddScreen() {
  const router = useRouter();
  const [titulo, setTitulo] = useState("");
  const [texto, setTexto] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  // [OCR DESATIVADO] const [isExtracting, setIsExtracting] = useState(false);

  // Auto-save Draft
  useEffect(() => {
    saveEssayDraft(titulo, texto);
  }, [titulo, texto]);

  // Restore Draft on Mount
  useEffect(() => {
    promptRestoreDraft((dTitulo, dTexto) => {
      setTitulo(dTitulo);
      setTexto(dTexto);
    });
  }, []);

  const handleSubmit = async () => {
    // Validação extra por segurança
    const validationError = validateEssayInput(titulo, texto);
    if (validationError) {
      Alert.alert("Erro", validationError);
      return;
    }

    setIsLoading(true);

    try {
      // Enviar redação para a API
      const response = await api.criarRedacao({
        tema: titulo,
        texto_redacao: texto,
      });

      // Navegar para a tela de resultados com o ID da redação
      router.push({
        pathname: "/(routes)/results",
        params: {
          redacaoId: response.id.toString(),
          titulo: titulo,
        },
      });

      // Limpar após envio e remover rascunho
      setTitulo("");
      setTexto("");
      await AsyncStorage.removeItem("atena_draft");
    } catch (error) {
      Alert.alert(
        "Erro",
        getErrorMessage(error, "Erro ao enviar redação. Tente novamente."),
      );
    } finally {
      setIsLoading(false);
    }
  };

  /* [OCR DESATIVADO - feature não entrará nesta release]
  const handleExtractFromSource = async (source: "camera" | "gallery") => {
    try {
      const uri = await pickEssayImageUri(source);
      if (!uri) return;

      setIsExtracting(true);
      const response = await api.extractTextFromImage(uri);
      applyExtractedText(response.texto, texto, setTexto);
    } catch (error) {
      Alert.alert(
        "Erro",
        getErrorMessage(error, "Não foi possível transcrever a imagem."),
      );
    } finally {
      setIsExtracting(false);
    }
  };

  const handleScanPress = () => {
    promptScanEssaySource(handleExtractFromSource);
  };
  */

  const podeEnviar = isEssayValid(titulo, texto);
  const isTituloInvalido = isInvalidLength(titulo.length, MIN_TITULO_LENGTH);
  const isTextoInvalido = isInvalidLength(texto.length, MIN_TEXTO_LENGTH);
  const isSubmitDisabled = !podeEnviar || isLoading;
  const showHelperText = !podeEnviar && !isLoading;

  return (
    <SafeAreaView style={styles.container} edges={["top"]}>
      <Header />

      <KeyboardAvoidingView
        style={styles.keyboardView}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        keyboardVerticalOffset={0}
      >
        <ScrollView
          style={styles.scrollView}
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <View style={styles.content}>
            {/* Campo de Título */}
            <View style={styles.section}>
              <View style={styles.sectionHeader}>
                <View style={styles.titleWithIcon}>
                  <Text style={styles.sectionTitle}>Título da Redação</Text>
                </View>
                <Text
                  style={[
                    styles.countBadge,
                    isTituloInvalido && styles.countBadgeError,
                  ]}
                >
                  {titulo.length}/{MAX_TITULO_LENGTH}
                </Text>
              </View>
              <TextInput
                style={[styles.titleInput, isTituloInvalido && styles.inputError]}
                placeholder="Digite o título da sua redação..."
                placeholderTextColor={Colors.textSecondary}
                value={titulo}
                onChangeText={setTitulo}
                maxLength={MAX_TITULO_LENGTH}
              />
              {isTituloInvalido && (
                <Text style={styles.errorText}>
                  Mínimo de {MIN_TITULO_LENGTH} caracteres
                </Text>
              )}
            </View>

            {/* Área de Input */}
            <View style={styles.inputSection}>
              <View style={styles.textInputContainer}>
                <View style={styles.sectionHeader}>
                  <Text style={styles.sectionTitle}>Texto da Redação</Text>
                  <View style={styles.headerActions}>
                    {/* [OCR DESATIVADO - feature não entrará nesta release]
                    <TouchableOpacity
                      style={[
                        styles.scanButton,
                        isExtracting && styles.scanButtonDisabled,
                      ]}
                      onPress={handleScanPress}
                      disabled={isExtracting || isLoading}
                      activeOpacity={0.7}
                      accessibilityLabel="Escanear foto da redação"
                      accessibilityRole="button"
                    >
                      {renderScanButtonContent(isExtracting)}
                    </TouchableOpacity>
                    */}
                    <Text
                      style={[
                        styles.countBadge,
                        isTextoInvalido && styles.countBadgeError,
                      ]}
                    >
                      {texto.length}/{MAX_TEXTO_LENGTH}
                    </Text>
                  </View>
                </View>
                <TextInput
                  style={[styles.textInput, isTextoInvalido && styles.inputError]}
                  placeholder="Digite ou cole o texto da sua redação aqui (mínimo 300 caracteres)..."
                  placeholderTextColor={Colors.textSecondary}
                  multiline
                  // [OCR DESATIVADO] editable={!isExtracting}
                  value={texto}
                  onChangeText={setTexto}
                  textAlignVertical="top"
                  maxLength={MAX_TEXTO_LENGTH}
                />
                <View style={styles.inputFooter}>
                  {renderTextoFooter(texto.length, isTextoInvalido)}
                </View>
              </View>
            </View>

            {/* Botão de Enviar */}
            <TouchableOpacity
              style={[
                styles.submitButton,
                isSubmitDisabled && styles.submitButtonDisabled,
              ]}
              onPress={handleSubmit}
              disabled={isSubmitDisabled}
              activeOpacity={0.8}
            >
              {renderSubmitContent(isLoading, podeEnviar)}
            </TouchableOpacity>

            {showHelperText && (
              <Text style={styles.helperText}>
                {getHelperMessage(texto.length, titulo.length)}
              </Text>
            )}
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  keyboardView: {
    flex: 1,
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    flexGrow: 1,
    paddingBottom: 20,
  },
  content: {
    paddingHorizontal: 32,
    paddingTop: 20,
    paddingBottom: 20,
  },
  section: {
    marginBottom: 16,
  },
  sectionTitle: {
    color: Colors.text,
    ...Fonts.styles.subheading,
    marginBottom: 0, // Adjusted for row alignment
  },
  titleWithIcon: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  suggestionButton: {
    padding: 4,
  },
  titleInput: {
    backgroundColor: Colors.cardBackground,
    borderRadius: 12,
    padding: 14,
    color: Colors.text,
    fontSize: 15,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  inputSection: {
    minHeight: 300,
    marginBottom: 20,
  },
  textInputContainer: {
    minHeight: 300,
  },
  textInput: {
    backgroundColor: Colors.cardBackground,
    borderRadius: 16,
    padding: 16,
    color: Colors.text,
    fontSize: 15,
    height: 300,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  charCount: {
    color: Colors.textSecondary,
    fontSize: 12,
    textAlign: "right",
  },
  sectionHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 8,
    marginBottom: 10,
  },
  headerActions: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  scanButton: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: Colors.cardBackground,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  scanButtonDisabled: {
    opacity: 0.6,
  },
  scanButtonText: {
    color: Colors.primary,
    fontSize: 11,
    fontWeight: "600",
  },
  countBadge: {
    backgroundColor: Colors.cardBackground,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 8,
    fontSize: 10,
    color: Colors.textSecondary,
    borderWidth: 1,
    borderColor: Colors.border,
    overflow: "hidden",
  },
  countBadgeError: {
    borderColor: "#ff4a4a",
    color: "#ff4a4a",
  },
  inputError: {
    borderColor: "#ff4a4a",
  },
  errorText: {
    color: "#ff4a4a",
    fontSize: 12,
    marginTop: 6,
  },
  inputFooter: {
    marginTop: 12,
  },
  helperText: {
    color: Colors.textSecondary,
    fontSize: 13,
    textAlign: "center",
    marginTop: 16,
    fontStyle: "italic",
    paddingHorizontal: 20,
  },
  submitButtonBase: {
    backgroundColor: Colors.primary,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 16,
    paddingHorizontal: 24,
    borderRadius: 12,
    gap: 10,
  },
  submitButton: {
    backgroundColor: Colors.primary,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingVertical: 16,
    paddingHorizontal: 24,
    borderRadius: 12,
    gap: 10,
  },
  submitButtonDisabled: {
    backgroundColor: Colors.cardBackground,
    opacity: 0.5,
  },
  submitButtonText: {
    color: Colors.background,
    fontSize: 16,
    fontWeight: "600",
    marginTop: 5,
  },
  submitButtonTextDisabled: {
    color: Colors.textSecondary,
  },
  // Modal Styles
  modalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.8)",
    justifyContent: "center",
    alignItems: "center",
    padding: 24,
  },
  modalContent: {
    backgroundColor: Colors.cardBackground,
    borderRadius: 20,
    width: "100%",
    maxHeight: "80%",
    padding: 24,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  modalHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 20,
  },
  modalTitle: {
    color: Colors.text,
    fontSize: 20,
    fontWeight: "bold",
    flex: 1,
    marginLeft: 12,
  },
  modalScroll: {
    marginBottom: 20,
  },
  suggestedThemeLabel: {
    color: Colors.primary,
    fontSize: 12,
    fontWeight: "bold",
    textTransform: "uppercase",
    marginBottom: 8,
  },
  suggestedThemeText: {
    color: Colors.text,
    fontSize: 18,
    fontWeight: "600",
    lineHeight: 24,
  },
  divider: {
    height: 1,
    backgroundColor: Colors.border,
    marginVertical: 16,
  },
  motivatorCard: {
    backgroundColor: "rgba(255, 255, 255, 0.03)",
    padding: 12,
    borderRadius: 12,
    marginBottom: 10,
    borderLeftWidth: 2,
    borderLeftColor: Colors.primary,
  },
  motivatorText: {
    color: Colors.textSecondary,
    fontSize: 14,
    lineHeight: 20,
  },
  useThemeButton: {
    backgroundColor: Colors.primary,
    paddingVertical: 16,
    borderRadius: 12,
    alignItems: "center",
  },
  useThemeButtonText: {
    color: Colors.background,
    fontSize: 16,
    fontWeight: "bold",
  },
});
