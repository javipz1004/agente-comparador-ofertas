terraform {
  required_version = ">= 1.6"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # De momento el estado se guarda en local (terraform.tfstate, no se sube a git).
  # Cuando exista el storage del estado, descomentar y ejecutar: terraform init -migrate-state
    backend "azurerm" {
    resource_group_name  = "rg-agente-tfstate"
    storage_account_name = "sttfstateagentexxxxx"
    container_name       = "tfstate"
    key                  = "agente.tfstate"
  }
}

# La suscripción sale de la variable de entorno ARM_SUBSCRIPTION_ID y las credenciales de az login.
provider "azurerm" {
  features {}
  resource_provider_registrations = "none"
}
