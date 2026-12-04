variable "ubicacion" {
  description = "Región de Azure"
  type        = string
  default     = "swedencentral"
}

variable "prefijo" {
  description = "Prefijo de los nombres de los recursos"
  type        = string
  default     = "agente-ofertas"
}

variable "imagen_tag" {
  description = "Etiqueta de las imágenes del ACR. Vacía: las apps usan la imagen pública de prueba (primer apply, con el ACR aún vacío)"
  type        = string
  default     = ""
}

# --- Configuración del agente (los secretos llegan por variables de entorno TF_VAR_..., nunca en archivos) ---

variable "openai_endpoint" {
  description = "Endpoint de Azure OpenAI, acabado en /openai/v1/"
  type        = string
}

variable "openai_deployment" {
  description = "Nombre del deployment del modelo"
  type        = string
  default     = "gpt-5-mini"
}

variable "openai_api_key" {
  description = "Clave de Azure OpenAI"
  type        = string
  sensitive   = true
}

variable "api_key_agente" {
  description = "Clave que deben enviar los clientes de POST /chat (cabecera X-API-Key)"
  type        = string
  sensitive   = true
}

variable "email_alertas" {
  description = "Correo que recibe las alertas de Application Insights"
  type        = string
}
